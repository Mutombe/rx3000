//! Putting a downloaded file where the person who asked for it will find it.
//!
//! A browser has a downloads folder, a downloads shelf and a history of what it
//! has fetched. A WebView has none of those: it is a window with a web page in
//! it, and the ordinary `<a download>` that works everywhere else either opens
//! a dialog nobody was expecting or writes the file somewhere the person never
//! looks. Either way the honest report from a counter is "I exported it and I
//! cannot see it", which is what happened here.
//!
//! So the shell writes the file itself, to the folder Windows already calls
//! Downloads, and says where it put it.
//!
//! THE FOLDER IS THE SYSTEM'S, NOT A PATH IN THIS FILE.
//!
//! It is tempting to write `C:\Users\<somebody>\Downloads` and be done. That is
//! one machine's answer: a till signed in as a different user, a machine where
//! the profile lives on another drive, a folder the person has redirected to
//! OneDrive — each of those breaks it, and breaks it silently, writing to a
//! path that may not even exist. Windows knows where Downloads is for whoever
//! is logged in, so it is asked.
//!
//! A NAME IS NEVER OVERWRITTEN.
//!
//! Exporting the same report twice in a morning is normal, and the second one
//! silently replacing the first is a lost file. The second becomes "name (2)",
//! the way every browser has done it for twenty years.

use std::path::{Path, PathBuf};

use serde::Serialize;

/// Where a file went, so the page can say so rather than hope.
#[derive(Serialize)]
pub struct Saved {
    /// The full path, for showing and for opening.
    pub path: String,
    /// Just the file, for a sentence that fits on a toast.
    pub filename: String,
    /// The folder, for "it is in your Downloads folder".
    pub folder: String,
    /// True where the name had to change because one was already there.
    pub renamed: bool,
}

/// The folder Windows calls Downloads for whoever is signed in.
fn downloads_folder() -> Option<PathBuf> {
    // The user profile is the one directory every Windows account has, and
    // Downloads sits inside it. `USERPROFILE` is what Explorer itself uses.
    if let Some(profile) = std::env::var_os("USERPROFILE") {
        let folder = Path::new(&profile).join("Downloads");
        if folder.is_dir() {
            return Some(folder);
        }
        // A profile with no Downloads folder is unusual and not impossible —
        // a freshly provisioned till, a redirected profile part way through
        // setting itself up. Making it is better than refusing to save.
        if std::fs::create_dir_all(&folder).is_ok() {
            return Some(folder);
        }
    }
    // Not Windows, or no profile at all. HOME is the same idea elsewhere.
    if let Some(home) = std::env::var_os("HOME") {
        let folder = Path::new(&home).join("Downloads");
        if folder.is_dir() {
            return Some(folder);
        }
    }
    None
}

/// `report.xlsx` with something already called that becomes `report (2).xlsx`.
fn free_name(folder: &Path, filename: &str) -> (PathBuf, bool) {
    let first = folder.join(filename);
    if !first.exists() {
        return (first, false);
    }
    let path = Path::new(filename);
    let stem = path
        .file_stem()
        .and_then(|s| s.to_str())
        .unwrap_or("download");
    let ext = path.extension().and_then(|s| s.to_str());

    // Stops at a thousand rather than looping for ever on a folder somebody
    // has filled with the same name. A pharmacy will never see it.
    for n in 2..1000 {
        let candidate = match ext {
            Some(e) => format!("{stem} ({n}).{e}"),
            None => format!("{stem} ({n})"),
        };
        let full = folder.join(&candidate);
        if !full.exists() {
            return (full, true);
        }
    }
    (first, false)
}

/// Strip anything that would make a filename a path or a Windows refusal.
///
/// The name comes from a server header, so it is not this machine's to trust:
/// a `Content-Disposition` carrying `..\..\Windows\System32\drivers\etc\hosts`
/// must become a file in Downloads called `hosts`, not a write to anywhere
/// else. Only the last component is kept, and the characters Windows forbids
/// go with it.
fn tidy(filename: &str) -> String {
    let last = filename
        .rsplit(['/', '\\'])
        .next()
        .unwrap_or(filename)
        .trim();
    let cleaned: String = last
        .chars()
        .map(|c| match c {
            '<' | '>' | ':' | '"' | '|' | '?' | '*' => '-',
            c if (c as u32) < 0x20 => '-',
            c => c,
        })
        .collect();
    let cleaned = cleaned.trim_matches(['.', ' ']).to_string();
    if cleaned.is_empty() {
        "download".to_string()
    } else {
        cleaned
    }
}

/// Write a downloaded file into the Downloads folder and say where it went.
#[tauri::command]
pub fn save_download(filename: String, bytes: Vec<u8>) -> Result<Saved, String> {
    let folder = downloads_folder()
        .ok_or_else(|| "This machine has no Downloads folder that could be \
                        found or created.".to_string())?;
    let (path, renamed) = free_name(&folder, &tidy(&filename));

    std::fs::write(&path, &bytes).map_err(|e| {
        format!("The file could not be written to {}: {e}", folder.display())
    })?;

    Ok(Saved {
        filename: path
            .file_name()
            .and_then(|s| s.to_str())
            .unwrap_or("download")
            .to_string(),
        folder: folder.display().to_string(),
        path: path.display().to_string(),
        renamed,
    })
}

/// Open a saved file with whatever this machine opens that kind of file with.
///
/// WHY NOT A BLOB URL IN A TAB. The dialog that shows a filed prescription
/// used to open one by fetching the bytes, making an object URL and calling
/// `window.open`. In a browser that is blocked, because the fetch has to
/// finish first and the user gesture has expired by the time the window is
/// asked for; in this shell there is no tab to open it into at all, so the
/// press did nothing and the counter was told the file would not open.
///
/// Handing it to the machine costs a write and works for every kind of file
/// there is - a PDF opens in the PDF reader, a photograph in the picture
/// viewer, a Word document in Word - which is what a pharmacy filing
/// whatever the patient handed over actually needs. The pharmacy already
/// has its own copy either way; this is the one it keeps.
#[tauri::command]
pub fn open_download(path: String) -> Result<(), String> {
    let at = PathBuf::from(&path);
    if !at.exists() {
        return Err("That file is not there any more.".to_string());
    }
    #[cfg(windows)]
    {
        // `start` is a shell builtin rather than a program, so it is run
        // through cmd. The empty string is the window title: without it the
        // first quoted argument is taken for one and the file never opens.
        std::process::Command::new("cmd")
            .args(["/C", "start", "", &at.display().to_string()])
            .spawn()
            .map_err(|e| format!("The file would not open: {e}"))?;
        return Ok(());
    }
    #[cfg(not(windows))]
    {
        std::process::Command::new("xdg-open")
            .arg(&at)
            .spawn()
            .map_err(|e| format!("The file would not open: {e}"))?;
        Ok(())
    }
}

/// Open the folder a file is in, with the file picked out.
///
/// The step after "it saved" is always "where", and a path in a toast is
/// something to retype rather than somewhere to go.
#[tauri::command]
pub fn reveal_download(path: String) -> Result<(), String> {
    let at = PathBuf::from(&path);
    if !at.exists() {
        return Err("That file is not there any more.".to_string());
    }
    #[cfg(windows)]
    {
        // `/select,` picks the file out in its folder. The comma is part of
        // the switch and Explorer is particular about it.
        std::process::Command::new("explorer")
            .arg(format!("/select,{}", at.display()))
            .spawn()
            .map_err(|e| format!("The folder would not open: {e}"))?;
        return Ok(());
    }
    #[cfg(not(windows))]
    {
        let folder = at.parent().unwrap_or(&at);
        std::process::Command::new("xdg-open")
            .arg(folder)
            .spawn()
            .map_err(|e| format!("The folder would not open: {e}"))?;
        Ok(())
    }
}

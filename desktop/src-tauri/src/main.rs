// RX5000 desktop shell.
//
// The reason this exists rather than a browser bookmark: a pharmacy till is not
// a web page. It talks to a receipt printer, a cash drawer and a fiscal device,
// it must survive the internet being down, and it should open when the machine
// does without anyone typing an address. The device agent already owns the
// hardware; this shell owns the window and, critically, *which server the till
// talks to*.
//
// That last point is the whole design. Each pharmacy runs its own backend on
// the premises. A build with a hard-coded URL would be a build per customer,
// which is not a product. So the server address is configuration, resolved in
// this order:
//
//   1. RX5000_SERVER in the environment  (an operator overriding for one run;
//      RX3000_SERVER is still read, so an existing deployment keeps working)
//   2. server.txt beside the executable  (what the installer or IT writes)
//   3. http://localhost:8177             (the single-machine pharmacy)
//
// Wrong-server is the failure that wastes a support call, so the resolved
// address is written to the log at startup and shown on the This Till
// screen. Not in the window title: that is what a customer reads across
// the top of their own software, and our hosting is not their business.

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod printing;
mod reader;
mod saving;

use std::{env, fs, path::PathBuf};

/// Where a fresh install points before anybody configures it.
///
/// The hosted service, so that downloading the app is the whole of getting
/// started: no Python, no database, no server to stand up first. An install
/// that opens on a "cannot connect" banner is one nobody gets past.
///
/// A pharmacy running its own box overrides this without a rebuild — put the
/// address in `server.txt` beside the executable, or set `RX5000_SERVER`.
/// Deliberately not "whichever backend happens to be running": a machine with
/// a stale local database would silently adopt it, and two tills showing
/// different stock with no indication why is a worse failure than a clear
/// "cannot connect". Switching is explicit, and the bound address is on the
/// This Till screen so you can see which one you are on. It used to say the
/// title bar here, which is where it was before the note in `setup` below
/// took it out: a pharmacy should not read our hosting provider across the
/// top of their own software.
const DEFAULT_SERVER: &str = "https://rx3000-api-pthr.onrender.com";

/// Where this till's backend lives.
fn resolve_server() -> String {
    if let Ok(from_env) = env::var("RX5000_SERVER").or_else(|_| env::var("RX3000_SERVER")) {
        let trimmed = from_env.trim().to_string();
        if !trimmed.is_empty() {
            return trimmed;
        }
    }
    if let Some(path) = server_file() {
        if let Ok(contents) = fs::read_to_string(&path) {
            // First non-empty, non-comment line. A config file people edit by
            // hand acquires comments, and a comment read as a URL is a support
            // call that starts "it says it cannot connect".
            //
            // The byte order mark has to go first. Notepad and PowerShell both
            // write one, and it sits invisibly in front of the first character,
            // so a leading '#' stops looking like a comment and the till adopts
            // the comment as its server address. Found by running the thing.
            for line in contents.lines() {
                let line = line.trim().trim_start_matches('\u{feff}').trim();
                if !line.is_empty() && !line.starts_with('#') {
                    return line.trim_end_matches('/').to_string();
                }
            }
        }
    }
    DEFAULT_SERVER.to_string()
}

fn server_file() -> Option<PathBuf> {
    let exe = env::current_exe().ok()?;
    Some(exe.parent()?.join("server.txt"))
}

/// Where this machine's enrolment is kept.
///
/// Beside `server.txt`, and for the same reasons: it is per machine, it
/// survives a cleared webview and a reinstalled front end, and IT can read it,
/// copy it to a replacement till, or delete it with a text editor.
///
/// The honest counter-argument is that anybody at the machine can read this
/// file. It is accepted, because a terminal token is NOT authority. It says
/// only "this machine is in this shop", and on its own it opens nothing at
/// all: somebody's own four-digit code is still required on top of it, and
/// whoever can read the file is already standing in the pharmacy. What it
/// buys is that the same four digits typed into a laptop at home are refused,
/// which is the whole reason four digits are defensible at a counter.
fn terminal_file() -> Option<PathBuf> {
    let exe = env::current_exe().ok()?;
    Some(exe.parent()?.join("terminal.txt"))
}

/// This machine's enrolment, or an empty string if it has none.
///
/// Empty is the ordinary answer for a fresh install, and the application
/// treats it as "ask for a username and a password" rather than as a fault.
///
/// Read with `server.txt`'s rules, which were arrived at by running the thing:
/// the first non-empty, non-comment line, with the byte order mark stripped
/// first. Notepad and PowerShell both write one, it sits invisibly in front of
/// the first character, and a leading '#' then stops looking like a comment.
fn read_terminal() -> String {
    if let Some(path) = terminal_file() {
        if let Ok(contents) = fs::read_to_string(&path) {
            for line in contents.lines() {
                let line = line.trim().trim_start_matches('\u{feff}').trim();
                if !line.is_empty() && !line.starts_with('#') {
                    return line.to_string();
                }
            }
        }
    }
    String::new()
}

/// Exposed so the This Till screen can say whether this machine is enrolled.
#[tauri::command]
fn rx5000_terminal() -> String {
    read_terminal()
}

/// Write the enrolment this machine was just granted.
///
/// The path is fixed by `terminal_file()` and is deliberately NOT an argument.
/// A command that took a path would let a page in the webview write a file
/// anywhere the user can, which is a far larger thing than this feature needs
/// and is the shape of hole that gets found later.
///
/// A header comment goes in with it, because this is a file somebody will
/// open in Notepad while wondering what it is.
#[tauri::command]
fn rx5000_enrol(token: String) -> Result<String, String> {
    let token = token.trim().to_string();
    if token.is_empty() {
        return Err("No enrolment was supplied.".into());
    }
    let path = terminal_file().ok_or("Could not find where this program is installed.")?;
    let body = format!(
        "# RX5000 - this machine's enrolment.\n\
         # It says which shop this machine is in, so four-digit codes work here.\n\
         # It is not a password and grants nothing on its own. Delete this file\n\
         # to stop codes working on this machine.\n\
         {token}\n"
    );
    fs::write(&path, body).map_err(|e| format!("Could not save the enrolment: {e}"))?;
    Ok(path.to_string_lossy().to_string())
}

/// Exposed to the front end so it knows where to send its requests, and so the
/// System screen can show the operator which server this till is bound to.
#[tauri::command]
fn rx5000_server() -> String {
    resolve_server()
}

fn server_for_script() -> String {
    resolve_server()
}

fn main() {
    let server = resolve_server();
    println!("RX5000 desktop starting against {server}");

    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .plugin(tauri_plugin_updater::Builder::new().build())
        .plugin(tauri_plugin_process::init())
        // Injected before any page script runs, so the API layer knows where to
        // send its first request rather than resolving it asynchronously and
        // firing the first few calls at the wrong place.
        .append_invoke_initialization_script(format!(
            "window.__RX5000_SERVER__ = {:?};", server_for_script()
        ))
        // The enrolment, injected the same way and for the same reason: the
        // API layer puts it on every request, so it has to be in place before
        // the first one rather than fetched a moment later. A machine with no
        // enrolment injects an empty string, which the front end reads as
        // "this is not a terminal" - the same answer a browser gives.
        .append_invoke_initialization_script(format!(
            "window.__RX5000_TERMINAL__ = {:?};", read_terminal()
        ))
        .invoke_handler(tauri::generate_handler![
            rx5000_server,
            rx5000_terminal,
            rx5000_enrol,
            printing::list_printers,
            printing::default_printer,
            printing::print_raw,
            printing::print_page,
            printing::print_raster,
            // The counter's fingerprint reader, which a web page cannot reach
            // through SecuGen's own loopback certificate. See reader.rs.
            reader::secugen_post,
            reader::secugen_port,
            saving::save_download,
            saving::open_download,
            saving::reveal_download,
        ])
        .setup(move |_app| {
            // The window keeps the title the configuration gives it: the name
            // of the product, and nothing else.
            //
            // It used to append the bound server, so a pharmacy read
            // "RX5000 Pharmacy Suite — https://rx3000-api.onrender.com" across
            // the top of their own software: our hosting provider, an internal
            // project name that is not the product's name any more, and an
            // endpoint. None of it is theirs.
            //
            // The reason it was there is still a good one — on a counter with
            // four tills, "which one is pointed at the wrong box" should be
            // answerable by looking. It is answered on the This Till screen
            // now, which exists to say what this machine is connected to, and
            // which works over a telephone in a way a title bar does not.
            let _ = &server;
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("RX5000 failed to start");
}

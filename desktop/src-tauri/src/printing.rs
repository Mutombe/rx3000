//! Printing straight to a printer, with no dialog.
//!
//! A dispensary prints a label for every item on every script. A print dialog
//! in that loop is a keystroke and a decision each time, and the person doing
//! it has a queue at the counter — so the labels have to come off the roll the
//! moment the sale completes, the way they do on every other till in the trade.
//!
//! A browser cannot do this: `window.print()` always asks. So the shell does
//! it, sending bytes straight to the Windows spooler in RAW mode, which is how
//! ESC/POS and ZPL are meant to be delivered. The printer's own driver is
//! bypassed entirely — the bytes are the document.
//!
//! This lives in the desktop app rather than in a separate service on purpose:
//! a pharmacy downloads one thing.

#[cfg(windows)]
mod windows_impl {
    use std::ffi::c_void;
    use std::iter::once;
    use std::os::windows::ffi::OsStrExt;

    // Declared here rather than pulling in a Windows bindings crate. Four
    // functions and two structs, against several hundred megabytes of generated
    // bindings and the build time that comes with them — on a project whose
    // installer is two megabytes.
    // Printing a PAGE goes through the shell rather than the spooler, so it
    // needs one function from a different library. See `print_page`.
    #[link(name = "shell32")]
    extern "system" {
        fn ShellExecuteW(
            hwnd: *mut c_void,
            verb: *const u16,
            file: *mut u16,
            params: *mut u16,
            directory: *const u16,
            show: i32,
        ) -> *mut c_void;
    }

    #[link(name = "winspool")]
    extern "system" {
        fn GetDefaultPrinterW(buffer: *mut u16, chars: *mut u32) -> i32;
        fn OpenPrinterW(name: *mut u16, handle: *mut *mut c_void, defaults: *mut c_void) -> i32;
        fn ClosePrinter(handle: *mut c_void) -> i32;
        fn StartDocPrinterW(handle: *mut c_void, level: u32, info: *mut DocInfo1) -> u32;
        fn EndDocPrinter(handle: *mut c_void) -> i32;
        fn StartPagePrinter(handle: *mut c_void) -> i32;
        fn EndPagePrinter(handle: *mut c_void) -> i32;
        fn WritePrinter(handle: *mut c_void, buf: *const c_void, len: u32, written: *mut u32) -> i32;
        fn EnumPrintersW(flags: u32, name: *mut u16, level: u32, buf: *mut u8,
                         buf_size: u32, needed: *mut u32, returned: *mut u32) -> i32;
    }

    #[repr(C)]
    struct DocInfo1 {
        doc_name: *mut u16,
        output_file: *mut u16,
        datatype: *mut u16,
    }

    /// What Windows knows about one printer.
    ///
    /// Level 2 rather than the level 4 this used, because level 4 carries the
    /// name and nothing else — and the name alone cannot say what language the
    /// printer speaks when somebody has renamed it to "Labels". The DRIVER
    /// says: "ZDesigner ZD421-203dpi ZPL". That is what lets the application
    /// work out how to talk to a roll instead of asking a pharmacist to pick a
    /// printer language out of a list.
    ///
    /// Only the first five fields are read. The rest are declared so the
    /// struct is the size Windows expects, because the array is walked by
    /// stride.
    #[repr(C)]
    struct PrinterInfo2 {
        server_name: *mut u16,
        printer_name: *mut u16,
        share_name: *mut u16,
        port_name: *mut u16,
        driver_name: *mut u16,
        comment: *mut u16,
        location: *mut u16,
        dev_mode: *mut c_void,
        sep_file: *mut u16,
        print_processor: *mut u16,
        datatype: *mut u16,
        parameters: *mut u16,
        security_descriptor: *mut c_void,
        attributes: u32,
        priority: u32,
        default_priority: u32,
        start_time: u32,
        until_time: u32,
        status: u32,
        jobs: u32,
        average_ppm: u32,
    }

    /// A printer, as the application sees it.
    #[derive(serde::Serialize)]
    pub struct Printer {
        pub name: String,
        pub driver: String,
        pub port: String,
    }

    /// Read a null-terminated wide string Windows owns.
    unsafe fn from_wide(ptr: *const u16) -> String {
        if ptr.is_null() {
            return String::new();
        }
        let mut len = 0usize;
        while *ptr.add(len) != 0 {
            len += 1;
        }
        String::from_utf16_lossy(std::slice::from_raw_parts(ptr, len))
    }

    const PRINTER_ENUM_LOCAL: u32 = 0x0000_0002;
    const PRINTER_ENUM_CONNECTIONS: u32 = 0x0000_0004;

    fn wide(value: &str) -> Vec<u16> {
        std::ffi::OsStr::new(value).encode_wide().chain(once(0)).collect()
    }

    /// The printer Windows would print to if nobody chose one.
    ///
    /// WHY THE SHELL HAS TO ANSWER THIS.
    ///
    /// `list` says what is installed and nothing about which one matters. A
    /// till with four printers and no label roll chosen has to fall back on
    /// something, and the only defensible something is the one the print
    /// dialog itself would have pre-selected: sending the document straight
    /// there is what pressing Enter in that dialog does, minus the keystroke.
    ///
    /// Empty rather than an error when there is no default. A machine with no
    /// printers at all is a normal state, not a fault to report.
    pub fn default_name() -> String {
        unsafe {
            // The first call is expected to fail with ERROR_INSUFFICIENT_BUFFER
            // and sets `chars` to the length it wants, the null included.
            let mut chars = 0u32;
            GetDefaultPrinterW(std::ptr::null_mut(), &mut chars);
            if chars == 0 {
                return String::new();
            }
            let mut buffer = vec![0u16; chars as usize];
            if GetDefaultPrinterW(buffer.as_mut_ptr(), &mut chars) == 0 {
                return String::new();
            }
            // `chars` now counts the characters written, the null among them.
            let used = (chars as usize).min(buffer.len()).saturating_sub(1);
            String::from_utf16_lossy(&buffer[..used])
        }
    }

    /// Every printer this machine can see, local and networked.
    pub fn list() -> Result<Vec<Printer>, String> {
        unsafe {
            let flags = PRINTER_ENUM_LOCAL | PRINTER_ENUM_CONNECTIONS;
            let mut needed = 0u32;
            let mut returned = 0u32;
            // First call sizes the buffer; it is expected to fail.
            EnumPrintersW(flags, std::ptr::null_mut(), 2, std::ptr::null_mut(), 0,
                          &mut needed, &mut returned);
            if needed == 0 {
                return Ok(Vec::new());
            }
            let mut buffer = vec![0u8; needed as usize];
            let ok = EnumPrintersW(flags, std::ptr::null_mut(), 2, buffer.as_mut_ptr(),
                                   needed, &mut needed, &mut returned);
            if ok == 0 {
                return Err("Windows would not list the printers on this machine.".into());
            }
            let infos = buffer.as_ptr() as *const PrinterInfo2;
            let mut out = Vec::with_capacity(returned as usize);
            for i in 0..returned as usize {
                let entry = &*infos.add(i);
                if entry.printer_name.is_null() {
                    continue;
                }
                out.push(Printer {
                    name: from_wide(entry.printer_name),
                    driver: from_wide(entry.driver_name),
                    port: from_wide(entry.port_name),
                });
            }
            out.sort_by(|a, b| a.name.cmp(&b.name));
            Ok(out)
        }
    }

    /// Send bytes to a named printer as a RAW job — no driver, no dialog.
    /// Print a file through the printer's own driver.
    ///
    /// `ShellExecuteW` with the "printto" verb is the documented way to send a
    /// document to a NAMED printer; "print" would use the default one, which is
    /// not good enough here — the whole point is that the claim copy goes to
    /// the A4 laser and not to the label roll.
    pub fn print_page(printer: &str, data: &[u8]) -> Result<(), String> {
        use std::io::Write;

        if printer.trim().is_empty() {
            return Err("No printer was named.".into());
        }
        if data.is_empty() {
            return Err("There was nothing to print.".into());
        }

        // A unique name per job: two scripts finishing in the same second must
        // not overwrite each other's file while the spooler is still reading.
        let stamp = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|d| d.as_nanos())
            .unwrap_or(0);
        let path = std::env::temp_dir().join(format!("rx5000-{stamp}.pdf"));

        std::fs::File::create(&path)
            .and_then(|mut f| f.write_all(data))
            .map_err(|e| format!("Could not write the document to print: {e}"))?;

        let result = unsafe {
            let verb = wide("printto");
            let mut file = wide(path.to_string_lossy().as_ref());
            // The printer name is the parameter to "printto", and it is quoted
            // because a Windows printer is very often called something with a
            // space in it.
            let mut args = wide(&format!("\"{printer}\""));
            ShellExecuteW(
                std::ptr::null_mut(),
                verb.as_ptr(),
                file.as_mut_ptr(),
                args.as_mut_ptr(),
                std::ptr::null(),
                0, // SW_HIDE — nothing should appear on a till's screen
            )
        };

        // ShellExecuteW returns a value greater than 32 on success. The codes
        // at or below it are errors, and the two worth naming are the ones a
        // pharmacy can actually act on.
        let code = result as isize;
        let outcome = if code > 32 {
            Ok(())
        } else if code == 31 {
            // SE_ERR_NOASSOC, and the reason the default label route could not
            // work on a stock Windows 11: Edge owns PDFs and does not register
            // the "printto" verb. Says what to do rather than naming a verb.
            Err(format!(
                "This till has no application that can print a PDF to a chosen \
                 printer, so \"{printer}\" could not be reached this way. If it \
                 is a label printer, set This till, Printers to ZPL. Otherwise \
                 install a PDF reader such as Adobe Reader."))
        } else {
            Err(format!(
                "Windows would not print to \"{printer}\" (code {code}). Check it \
                 is still installed and not paused."))
        };

        // Deleted on a delay: the spooler reads the file after this call
        // returns, and removing it immediately races the print and produces an
        // empty job — a fault that only shows up on a slower machine.
        let doomed = path.clone();
        std::thread::spawn(move || {
            std::thread::sleep(std::time::Duration::from_secs(45));
            let _ = std::fs::remove_file(doomed);
        });

        outcome
    }

    pub fn print_raw(printer: &str, data: &[u8]) -> Result<usize, String> {
        if printer.trim().is_empty() {
            return Err("No printer was named.".into());
        }
        if data.is_empty() {
            return Err("There was nothing to print.".into());
        }
        unsafe {
            let mut name = wide(printer);
            let mut handle: *mut c_void = std::ptr::null_mut();
            if OpenPrinterW(name.as_mut_ptr(), &mut handle, std::ptr::null_mut()) == 0 {
                return Err(format!(
                    "Windows cannot find a printer called \"{printer}\". It may have \
                     been renamed, switched off or unplugged. Choose it again under \
                     This till, Printers."));
            }
            // Every early return past this point has to close the handle, so the
            // work is done in a closure and the handle is closed once after it.
            let result = (|| -> Result<usize, String> {
                let mut doc_name = wide("RX5000 label");
                let mut datatype = wide("RAW");
                let mut info = DocInfo1 {
                    doc_name: doc_name.as_mut_ptr(),
                    output_file: std::ptr::null_mut(),
                    datatype: datatype.as_mut_ptr(),
                };
                // WHAT A PERSON AT A COUNTER CAN DO ABOUT IT.
                //
                // These said "The printer accepted no document" and "The
                // printer accepted no page", which is what the Windows call
                // returned and tells a dispenser nothing. Windows refuses a
                // job here for three reasons in practice, and all three are
                // things somebody standing at the printer can see and fix.
                if StartDocPrinterW(handle, 1, &mut info) == 0 {
                    return Err(format!(
                        "\"{printer}\" would not take the job. It is usually \
                         switched off, out of paper, or paused in Windows. \
                         Check the printer, then print again."));
                }
                if StartPagePrinter(handle) == 0 {
                    EndDocPrinter(handle);
                    return Err(format!(
                        "\"{printer}\" took the job and then would not start a \
                         label. Check the roll is loaded and the cover is shut."));
                }
                let mut written = 0u32;
                let ok = WritePrinter(handle, data.as_ptr() as *const c_void,
                                      data.len() as u32, &mut written);
                EndPagePrinter(handle);
                EndDocPrinter(handle);
                if ok == 0 {
                    return Err(format!(
                        "\"{printer}\" stopped part way through the label. Check \
                         the cable and the roll, then print again."));
                }
                Ok(written as usize)
            })();
            ClosePrinter(handle);
            result
        }
    }
}

#[cfg(not(windows))]
mod windows_impl {
    #[derive(serde::Serialize)]
    pub struct Printer {
        pub name: String,
        pub driver: String,
        pub port: String,
    }

    pub fn list() -> Result<Vec<Printer>, String> {
        // Linux and macOS reach a thermal printer through CUPS or a device
        // node, which is a different job from this one. Reported honestly so
        // the application offers the print dialog instead of a broken button.
        Ok(Vec::new())
    }

    pub fn default_name() -> String {
        String::new()
    }

    pub fn print_raw(_printer: &str, _data: &[u8]) -> Result<usize, String> {
        Err("Direct printing is only wired up for Windows on this build.".into())
    }

    pub fn print_page(_printer: &str, _data: &[u8]) -> Result<(), String> {
        Err("Direct printing is only wired up for Windows on this build.".into())
    }
}

/// The printer Windows would have used if nobody chose one.
///
/// Empty where there is none, which is not a fault: it means the application
/// has nothing to fall back on and will open the dialog, exactly as before.
#[tauri::command]
pub fn default_printer() -> String {
    windows_impl::default_name()
}

/// Printers this machine can see. Empty means "use the print dialog".
///
/// Each carries its driver, because that is what says which language the
/// printer speaks and therefore how a label has to be sent to it.
#[tauri::command]
pub fn list_printers() -> Result<Vec<windows_impl::Printer>, String> {
    windows_impl::list()
}

/// Print bytes on a named printer with no dialog.
///
/// Takes the payload as numbers because that is what survives the bridge
/// between the web page and the shell without an encoding argument to get
/// wrong; ESC/POS is not text and must not be treated as any.
#[tauri::command]
pub fn print_raw(printer: String, data: Vec<u8>) -> Result<usize, String> {
    windows_impl::print_raw(&printer, &data)
}

/// Print a page document — a PDF — on a named printer, through its driver.
///
/// Deliberately not `print_raw`. That sends bytes to the spooler in RAW mode
/// with the driver bypassed, which is what a thermal roll wants and what an A4
/// laser cannot do anything with: it prints the PDF's source as text, or ejects
/// blank pages until somebody turns it off.
///
/// A page needs the driver, so the file goes through the shell's print verb —
/// the same path as right-clicking a PDF and choosing a printer.
#[tauri::command]
pub fn print_page(printer: String, data: Vec<u8>) -> Result<(), String> {
    windows_impl::print_page(&printer, &data)
}

//! The fingerprint reader at the counter, read by the shell itself.
//!
//! WHY THIS IS NOT A FETCH IN THE WEB PAGE
//!
//! SecuGen's reader is owned by their own Windows service, `SgiBioSrv`, which
//! offers it over loopback at `https://localhost:8000/SGIFPCapture`. That is a
//! perfectly ordinary HTTP POST, and the page cannot make it: the service
//! presents a certificate issued to `localhost`, which no authority will ever
//! vouch for, so a browser refuses the connection until a human clicks through
//! a warning page. SecuGen's own documentation tells people to go to
//! `https://localhost:8000/SGIFPCapture` in their browser once and accept the
//! exception - which is why their demo page works in Edge and nothing worked in
//! ours. A WebView2 profile is not the browser the pharmacist clicked in, there
//! is no warning page to click inside an app window, and asking a dispensary to
//! click through a certificate warning to hand over medicine is not a workflow.
//!
//! WHY NOT THROUGH THE DEVICE AGENT
//!
//! There is a Python driver for this reader in `device-agent/biometric.py` and
//! it works - but the device agent is a separate program that a pharmacy has to
//! install, with a Python runtime behind it, and the installer does not ship it.
//! So on a real till the reader was installed, the service was running,
//! SecuGen's own demo scanned a finger, and RX5000 reported no reader: the
//! missing piece was ours. Printing lives in this shell for exactly the same
//! reason - "a pharmacy downloads one thing" - and so does this.
//!
//! WHY IT IS WinHTTP AND NOT AN HTTP CRATE
//!
//! An HTTP client with TLS would add a megabyte of dependencies and a
//! certificate store to a two-megabyte installer, to call one URL on the
//! machine it is running on. Windows already has a client that can be told to
//! accept a loopback certificate, and this file declares the seven functions it
//! needs the same way `printing.rs` declares the spooler's five.
//!
//! WHAT IT WILL NOT DO
//!
//! Only loopback. Certificate errors are ignored on this connection, which is
//! only defensible because the bytes never leave the machine, so the command
//! refuses any host that is not `localhost` or `127.0.0.1` rather than becoming
//! a general-purpose way to make unverified requests from the page.
//!
//! The template is returned to the caller and nothing here keeps it. It is not
//! logged: an error is reported by number and sentence, never with the body.

/// What the page asked for and what SecuGen said, kept narrow on purpose: the
/// URL, the form body and the timeout are decided in TypeScript, where the
/// agent's own driver already decides them, so the two paths send the same
/// request and this file holds no opinions about fingerprints at all.
#[tauri::command]
pub async fn secugen_post(
    url: String,
    body: String,
    timeout_ms: u32,
) -> Result<String, String> {
    // Parsed here rather than in the page, because the page is the thing being
    // constrained: whatever it sends, only loopback is reachable.
    let (host, port, path, secure) = split_url(&url)?;
    if host != "localhost" && host != "127.0.0.1" && host != "::1" {
        return Err(format!(
            "{host} is not this machine. The reader is read over loopback only."
        ));
    }
    #[cfg(windows)]
    {
        // Off the UI thread: a capture blocks until somebody puts a finger on
        // the glass, which is up to thirty seconds of a person deciding to.
        let timeout = timeout_ms.max(1_000);
        tauri::async_runtime::spawn_blocking(move || {
            windows_impl::post(&host, port, &path, secure, &body, timeout)
        })
        .await
        .map_err(|e| format!("The reader call could not be started: {e}"))?
    }
    #[cfg(not(windows))]
    {
        let _ = (port, path, secure, body, timeout_ms);
        Err("The reader is read through Windows on a till.".to_string())
    }
}

/// `https://localhost:8000/SGIFPCapture` in four parts, without a URL crate.
fn split_url(url: &str) -> Result<(String, u16, String, bool), String> {
    let (scheme, rest) = url
        .split_once("://")
        .ok_or_else(|| format!("{url} is not a URL this can use."))?;
    let secure = match scheme {
        "https" => true,
        "http" => false,
        other => return Err(format!("{other} is not http or https.")),
    };
    let (authority, path) = match rest.split_once('/') {
        Some((a, p)) => (a, format!("/{p}")),
        None => (rest, "/".to_string()),
    };
    let (host, port) = match authority.rsplit_once(':') {
        Some((h, p)) => (
            h.to_string(),
            p.parse::<u16>()
                .map_err(|_| format!("{p} is not a port number."))?,
        ),
        None => (authority.to_string(), if secure { 443 } else { 80 }),
    };
    Ok((host, port, path, secure))
}

#[cfg(windows)]
mod windows_impl {
    use std::ffi::c_void;
    use std::iter::once;

    type Handle = *mut c_void;

    // The seven WinHTTP calls this needs, declared rather than imported, in the
    // style `printing.rs` already uses for the spooler.
    #[link(name = "winhttp")]
    extern "system" {
        fn WinHttpOpen(
            agent: *const u16,
            access_type: u32,
            proxy: *const u16,
            proxy_bypass: *const u16,
            flags: u32,
        ) -> Handle;
        fn WinHttpConnect(session: Handle, host: *const u16, port: u16, reserved: u32) -> Handle;
        fn WinHttpOpenRequest(
            connect: Handle,
            verb: *const u16,
            object: *const u16,
            version: *const u16,
            referrer: *const u16,
            accept_types: *const *const u16,
            flags: u32,
        ) -> Handle;
        fn WinHttpSetOption(
            handle: Handle,
            option: u32,
            value: *const c_void,
            length: u32,
        ) -> i32;
        fn WinHttpSetTimeouts(
            handle: Handle,
            resolve: i32,
            connect: i32,
            send: i32,
            receive: i32,
        ) -> i32;
        fn WinHttpSendRequest(
            request: Handle,
            headers: *const u16,
            headers_len: u32,
            optional: *const c_void,
            optional_len: u32,
            total_len: u32,
            context: usize,
        ) -> i32;
        fn WinHttpReceiveResponse(request: Handle, reserved: *mut c_void) -> i32;
        fn WinHttpReadData(
            request: Handle,
            buffer: *mut c_void,
            to_read: u32,
            read: *mut u32,
        ) -> i32;
        fn WinHttpCloseHandle(handle: Handle) -> i32;
    }

    #[link(name = "kernel32")]
    extern "system" {
        fn GetLastError() -> u32;
    }

    const WINHTTP_ACCESS_TYPE_NO_PROXY: u32 = 1;
    const WINHTTP_FLAG_SECURE: u32 = 0x0080_0000;
    const WINHTTP_OPTION_SECURITY_FLAGS: u32 = 31;
    // The four complaints a certificate issued to `localhost` by nobody will
    // always produce: unknown authority, wrong name, wrong usage, out of date.
    const SECURITY_FLAG_IGNORE_UNKNOWN_CA: u32 = 0x0000_0100;
    const SECURITY_FLAG_IGNORE_CERT_WRONG_USAGE: u32 = 0x0000_0200;
    const SECURITY_FLAG_IGNORE_CERT_CN_INVALID: u32 = 0x0000_1000;
    const SECURITY_FLAG_IGNORE_CERT_DATE_INVALID: u32 = 0x0000_2000;

    /// A handle that closes itself, so an early return cannot leak one.
    struct Owned(Handle);
    impl Drop for Owned {
        fn drop(&mut self) {
            if !self.0.is_null() {
                unsafe { WinHttpCloseHandle(self.0) };
            }
        }
    }

    fn wide(text: &str) -> Vec<u16> {
        text.encode_utf16().chain(once(0)).collect()
    }

    pub fn post(
        host: &str,
        port: u16,
        path: &str,
        secure: bool,
        body: &str,
        timeout_ms: u32,
    ) -> Result<String, String> {
        let agent = wide("RX5000");
        let session = Owned(unsafe {
            WinHttpOpen(
                agent.as_ptr(),
                WINHTTP_ACCESS_TYPE_NO_PROXY,
                std::ptr::null(),
                std::ptr::null(),
                0,
            )
        });
        if session.0.is_null() {
            return Err(fault("Windows would not start an HTTP session"));
        }
        let ms = timeout_ms as i32;
        unsafe { WinHttpSetTimeouts(session.0, 5_000, 5_000, ms, ms) };

        let host_w = wide(host);
        let connect = Owned(unsafe { WinHttpConnect(session.0, host_w.as_ptr(), port, 0) });
        if connect.0.is_null() {
            return Err(fault(&format!("Could not reach {host}:{port}")));
        }

        let verb = wide("POST");
        let object = wide(path);
        let request = Owned(unsafe {
            WinHttpOpenRequest(
                connect.0,
                verb.as_ptr(),
                object.as_ptr(),
                std::ptr::null(),
                std::ptr::null(),
                std::ptr::null(),
                if secure { WINHTTP_FLAG_SECURE } else { 0 },
            )
        });
        if request.0.is_null() {
            return Err(fault("Could not open the request"));
        }

        if secure {
            // THE WHOLE REASON THIS FILE EXISTS. Their certificate is issued to
            // localhost and signed by nobody, and the connection does not leave
            // the machine, so these four complaints are noise. The host was
            // checked to be loopback before anything got here.
            let ignore: u32 = SECURITY_FLAG_IGNORE_UNKNOWN_CA
                | SECURITY_FLAG_IGNORE_CERT_WRONG_USAGE
                | SECURITY_FLAG_IGNORE_CERT_CN_INVALID
                | SECURITY_FLAG_IGNORE_CERT_DATE_INVALID;
            let ok = unsafe {
                WinHttpSetOption(
                    request.0,
                    WINHTTP_OPTION_SECURITY_FLAGS,
                    &ignore as *const u32 as *const c_void,
                    std::mem::size_of::<u32>() as u32,
                )
            };
            if ok == 0 {
                return Err(fault("Could not accept the loopback certificate"));
            }
        }

        let headers = wide("Content-Type: application/x-www-form-urlencoded");
        let bytes = body.as_bytes();
        let sent = unsafe {
            WinHttpSendRequest(
                request.0,
                headers.as_ptr(),
                u32::MAX, // -1: measure the header string itself
                bytes.as_ptr() as *const c_void,
                bytes.len() as u32,
                bytes.len() as u32,
                0,
            )
        };
        if sent == 0 {
            // 12029 is "cannot connect", which on loopback means their service
            // is not running - the one failure a pharmacy can act on.
            let code = unsafe { GetLastError() };
            if code == 12029 || code == 12007 {
                return Err(format!(
                    "Nothing answered at {host}:{port}. SecuGen's service \
                     (SgiBioSrv) is not running on this till."
                ));
            }
            return Err(fault("The request could not be sent"));
        }
        if unsafe { WinHttpReceiveResponse(request.0, std::ptr::null_mut()) } == 0 {
            return Err(fault("No answer came back from the reader's service"));
        }

        let mut out: Vec<u8> = Vec::new();
        let mut buf = [0u8; 8192];
        loop {
            let mut read: u32 = 0;
            let ok = unsafe {
                WinHttpReadData(
                    request.0,
                    buf.as_mut_ptr() as *mut c_void,
                    buf.len() as u32,
                    &mut read,
                )
            };
            if ok == 0 {
                return Err(fault("The answer could not be read"));
            }
            if read == 0 {
                break;
            }
            out.extend_from_slice(&buf[..read as usize]);
            // A template is a few kilobytes and an image is not asked for; a
            // megabyte means something other than SGIFPCapture is answering.
            if out.len() > 4 * 1024 * 1024 {
                return Err("The reader's service sent more than this expects.".to_string());
            }
        }
        String::from_utf8(out).map_err(|_| "The answer was not text.".to_string())
    }

    /// Windows' own error number with the sentence that frames it. The number
    /// matters: 12029 is a service that is not running, 12002 is a timeout, and
    /// a pharmacy reading this to us over the telephone can say which.
    fn fault(what: &str) -> String {
        format!("{what} (Windows error {})", unsafe { GetLastError() })
    }
}

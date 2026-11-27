use std::io::{self, BufRead, BufReader, Write};
use std::process::{Command, Stdio};

// MinimalChess writes an uppercase promotion piece. Fastchess checks UCI
// spelling strictly. Forward the move it chose, including its promotion type.
pub fn run(path: &str) -> io::Result<()> {
    let mut child = Command::new(path)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()?;
    let mut input = child.stdin.take().unwrap();
    std::thread::spawn(move || {
        for line in io::stdin().lock().lines().map_while(Result::ok) {
            if writeln!(input, "{line}")
                .and_then(|_| input.flush())
                .is_err()
                || line == "quit"
            {
                break;
            }
        }
    });
    for line in BufReader::new(child.stdout.take().unwrap()).lines() {
        let line = line?;
        if line.starts_with("bestmove ") {
            println!("{}", line.to_ascii_lowercase())
        } else {
            println!("{line}")
        }
    }
    if child.wait()?.success() {
        Ok(())
    } else {
        Err(io::Error::other("opponent exited with error"))
    }
}

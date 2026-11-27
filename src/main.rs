mod board;
use board::Board;

fn run() -> Result<(), String> {
    let args: Vec<_> = std::env::args().skip(1).collect();
    match args.as_slice() {
        [command, depth, fen] if command == "perft" => {
            let depth = depth.parse::<u8>().map_err(|_| "bad depth")?;
            println!("{}", Board::from_fen(fen)?.perft(depth));
        }
        _ => return Err("usage: chess-engine perft DEPTH \"FEN\"".into()),
    }
    Ok(())
}

fn main() -> std::process::ExitCode {
    match run() {
        Ok(()) => std::process::ExitCode::SUCCESS,
        Err(message) => {
            eprintln!("{message}");
            std::process::ExitCode::FAILURE
        }
    }
}

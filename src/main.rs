mod board;
use board::Board;

fn run() -> Result<(), String> {
    let args: Vec<_> = std::env::args().skip(1).collect();
    match args.as_slice() {
        [command, depth, fen] if command == "perft" => {
            let depth = depth.parse::<u8>().map_err(|_| "bad depth")?;
            println!("{}", Board::from_fen(fen)?.perft(depth));
        }
        [command, depth, fen, skip @ ..] if command == "divide" => {
            let depth = depth
                .parse::<u8>()
                .ok()
                .filter(|d| *d > 0)
                .ok_or("expected a positive depth")?;
            let mut cache = std::collections::HashMap::new();
            Board::from_fen(fen)?.legal_moves(|m, child| {
                let name = m.to_string();
                if !skip.contains(&name) {
                    println!("{} {}", name, child.cached_perft(depth - 1, &mut cache));
                }
            });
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

mod board;
mod champion;
mod eval;
mod game;
mod relay;
mod search;
mod selfplay;
mod uci;
use board::Board;

fn run() -> Result<(), String> {
    let args: Vec<_> = std::env::args().skip(1).collect();
    match args.as_slice() {
        [] => return uci::run(),
        [cmd] if cmd == "verify-games" => {
            use std::io::BufRead;
            for input in std::io::stdin().lock().lines() {
                let line = input.map_err(|e| e.to_string())?;
                let (fen, moves) = line.split_once('\t').ok_or("expected FEN and moves")?;
                let mut board = Board::from_fen(fen)?;
                let mut history = Vec::new();
                for name in moves.split_whitespace() {
                    let next = board.play(name)?;
                    history.push(board);
                    board = next;
                }
                let ending = if board.moves().is_empty() {
                    if !board.in_check() {
                        "1/2-1/2"
                    } else if board.side > 0 {
                        "0-1"
                    } else {
                        "1-0"
                    }
                } else if game::drawn(&board, &history) {
                    "1/2-1/2"
                } else {
                    "ongoing"
                };
                println!("{ending}");
            }
        }
        [cmd, path] if cmd == "relay" => return relay::run(path).map_err(|e| e.to_string()),
        [cmd, fen, moves @ ..] if cmd == "replay" => {
            let mut b = Board::from_fen(fen)?;
            for step in std::iter::once(None).chain(moves.iter().map(Some)) {
                if let Some(m) = step {
                    b = b.play(m)?;
                }
                println!(
                    "{}",
                    game::squares()
                        .map(|sq| "kqrbnp.PNBRQK".as_bytes()[(b.at(sq) + 6) as usize] as char)
                        .collect::<String>()
                );
            }
        }
        [cmd, net, fen] if cmd == "evaluate" => {
            let b = Board::from_fen(fen)?;
            let n = eval::Network::load(std::path::Path::new(net))?;
            println!("{}", eval::Acc::new(&b, Some(&n)).score(Some(&n), b.side));
        }
        [cmd, seed, nodes, path, options @ ..]
            if cmd == "selfplay" && (options.is_empty() || options == ["quiescence"]) =>
        {
            let net = if path == "material" {
                None
            } else {
                Some(eval::Network::load(std::path::Path::new(path))?)
            };
            selfplay::game(
                seed.parse().map_err(|_| "bad seed")?,
                nodes.parse().map_err(|_| "bad nodes")?,
                net.as_ref(),
                !options.is_empty(),
            );
        }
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

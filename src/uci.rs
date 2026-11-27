use crate::{
    board::Board,
    eval::Network,
    game::START,
    search::{self, Limits, MATE},
};
use std::{
    io::{self, BufRead},
    path::Path,
    sync::{
        Arc,
        atomic::{AtomicBool, Ordering},
    },
    thread::{self, JoinHandle},
    time::{Duration, Instant},
};

struct Worker {
    stop: Arc<AtomicBool>,
    ponder: Arc<AtomicBool>,
    handle: JoinHandle<()>,
}
fn finish(worker: &mut Option<Worker>) {
    if let Some(w) = worker.take() {
        w.stop.store(true, Ordering::Release);
        w.handle.join().expect("search thread");
    }
}
fn position(args: &[&str]) -> Result<(Board, Vec<Board>), String> {
    let split = args
        .iter()
        .position(|s| *s == "moves")
        .unwrap_or(args.len());
    let fen = match &args[..split] {
        ["startpos"] => START.to_owned(),
        ["fen", fields @ ..] => fields.join(" "),
        _ => return Err("bad position".into()),
    };
    let mut board = Board::from_fen(&fen)?;
    let mut hist = Vec::new();
    for m in args.get(split + 1..).unwrap_or_default() {
        let next = board.play(m)?;
        hist.push(board);
        board = next;
    }
    Ok((board, hist))
}
fn limits(args: &[&str], side: i8) -> Result<(Limits, bool, bool), String> {
    let mut l = Limits::default();
    let mut clock = None;
    let mut inc = 0u64;
    let mut mtg = 30;
    let mut i = 0;
    let mut infinite = false;
    let mut ponder = false;
    while i < args.len() {
        let key = args[i];
        i += 1;
        match key {
            "infinite" => infinite = true,
            "ponder" => ponder = true,
            "searchmoves" => {
                let start = i;
                while i < args.len()
                    && matches!(
                        args[i].as_bytes(),
                        [b'a'..=b'h', b'1'..=b'8', b'a'..=b'h', b'1'..=b'8', ..]
                    )
                {
                    i += 1
                }
                l.roots = Some(args[start..i].iter().map(|s| s.to_string()).collect());
            }
            "wtime" | "btime" | "winc" | "binc" | "movestogo" | "movetime" | "nodes" | "depth"
            | "mate" => {
                let n = args
                    .get(i)
                    .ok_or("missing go value")?
                    .parse::<i64>()
                    .map_err(|_| "invalid go value")?
                    .max(0) as u64;
                i += 1;
                match key {
                    "nodes" => l.nodes = n,
                    "depth" => l.depth = n.clamp(1, 96) as u8,
                    "mate" => l.depth = n.saturating_mul(2).clamp(1, 96) as u8,
                    "movestogo" => mtg = n.max(1),
                    "movetime" => l.time = Some(Duration::from_millis(n)),
                    "wtime" if side > 0 => clock = Some(n),
                    "btime" if side < 0 => clock = Some(n),
                    "winc" if side > 0 => inc = n,
                    "binc" if side < 0 => inc = n,
                    _ => {}
                }
            }
            _ => {}
        }
    }
    if infinite {
        l.time = None
    } else if l.time.is_none() {
        l.time = clock
            .map(|t| Duration::from_millis((t / mtg + inc / 2).min(t.saturating_sub(20)).max(1)));
    }
    Ok((l, infinite, ponder))
}

pub fn run() -> Result<(), String> {
    let mut board = Board::from_fen(START)?;
    let mut hist = Vec::new();
    let builtin = Arc::new(Network::from_bytes(crate::champion::WEIGHTS)?);
    let mut quiescence = crate::champion::QUIESCENCE;
    let mut debug = false;
    let mut worker = None;
    let mut net = Some(builtin.clone());
    for input in io::stdin().lock().lines() {
        let line = input.map_err(|e| e.to_string())?;
        let tokens: Vec<_> = line.split_whitespace().collect();
        let Some((&cmd, args)) = tokens.split_first() else {
            continue;
        };
        match cmd {
            "uci" => println!(
                "id name {}\nid author Local project\noption name EvalFile type string default builtin\noption name Quiescence type check default {}\noption name Ponder type check default false\nuciok",
                include_str!("../engine-name.txt").trim(),
                crate::champion::QUIESCENCE
            ),
            "debug" => debug = args == ["on"],
            "isready" => println!("readyok"),
            "quit" => break,
            "stop" => finish(&mut worker),
            "ponderhit" => {
                if let Some(w) = &worker {
                    w.ponder.store(false, Ordering::Release);
                }
            }
            "ucinewgame" => {
                finish(&mut worker);
                board = Board::from_fen(START)?;
                hist.clear();
            }
            "position" => {
                finish(&mut worker);
                match position(args) {
                    Ok((b, h)) => {
                        board = b;
                        hist = h
                    }
                    Err(e) => println!("info string {e}"),
                }
            }
            "setoption" => {
                if let ["name", "Quiescence", "value", value] = args {
                    quiescence = *value == "true";
                }
                if let ["name", "EvalFile", "value", parts @ ..] = args {
                    finish(&mut worker);
                    let path = parts.join(" ");
                    if path == "builtin" {
                        net = Some(builtin.clone());
                    } else if path == "material" {
                        net = None
                    } else {
                        match Network::load(Path::new(&path)) {
                            Ok(n) => net = Some(Arc::new(n)),
                            Err(e) => println!("info string invalid EvalFile {e}"),
                        }
                    }
                }
            }
            "go" => {
                finish(&mut worker);
                let (mut l, infinite, pondering) = match limits(args, board.side) {
                    Ok(p) => p,
                    Err(e) => {
                        println!("info string {e}");
                        continue;
                    }
                };
                l.quiescence = quiescence;
                if debug {
                    println!(
                        "info string search limits nodes {} depth {} clock {:?}",
                        l.nodes, l.depth, l.time
                    );
                }
                let stop = Arc::new(AtomicBool::new(false));
                let ponder = Arc::new(AtomicBool::new(pondering));
                let s = stop.clone();
                let p = ponder.clone();
                let h = hist.clone();
                let n = net.clone();
                let handle = thread::spawn(move || {
                    let start = Instant::now();
                    let r = search::search(board, &h, n.as_deref(), &l, &s, &p, |r| {
                        let score = if r.score.abs() >= MATE - 96 {
                            format!(
                                "mate {}",
                                r.score.signum() * ((MATE - r.score.abs() + 1) / 2)
                            )
                        } else {
                            format!("cp {}", r.score)
                        };
                        println!(
                            "info depth {} score {} nodes {} time {} pv {}",
                            r.depth,
                            score,
                            r.nodes,
                            start.elapsed().as_millis(),
                            r.best.unwrap()
                        );
                    });
                    while (infinite || p.load(Ordering::Acquire)) && !s.load(Ordering::Acquire) {
                        thread::sleep(Duration::from_millis(1));
                    }
                    println!(
                        "info nodes {}\nbestmove {}",
                        r.nodes,
                        r.best
                            .map(|m| m.to_string())
                            .unwrap_or_else(|| "0000".into())
                    );
                });
                worker = Some(Worker {
                    stop,
                    ponder,
                    handle,
                });
            }
            _ => {}
        }
    }
    finish(&mut worker);
    Ok(())
}

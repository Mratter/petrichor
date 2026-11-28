// UCI protocol. The search runs on a worker thread that owns the searcher
// (and so keeps its transposition table between moves); this thread keeps
// reading commands so that `stop`, `ponderhit` and `isready` answer at once.
use crate::engine::{self, Control, Limits, MATE, MATE_BOUND, Report, Searcher};
use crate::nnue::Network;
use crate::position::{Move, Position};
use std::io::{self, BufRead, Write};
use std::path::Path;
use std::sync::atomic::Ordering;
use std::sync::mpsc::{self, Sender};
use std::sync::Arc;
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};

enum Job {
    Go(Position, Vec<u64>, Limits, bool, Arc<Control>),
    NewGame,
    Configure(Option<Arc<Network>>, usize),
}

pub fn builtin_network() -> Option<Arc<Network>> {
    crate::champion::WEIGHTS.map(|bytes| Arc::new(Network::from_bytes(bytes).expect("embedded network")))
}

fn format_score(score: i32) -> String {
    if score.abs() >= MATE_BOUND {
        let plies = MATE - score.abs();
        format!("mate {}", score.signum() * (plies + 1) / 2)
    } else {
        format!("cp {score}")
    }
}

pub fn info_line(r: &Report) -> String {
    let ms = r.elapsed.as_millis().max(1);
    let pv: Vec<String> = r.pv.iter().map(Move::to_string).collect();
    format!(
        "info depth {} seldepth {} score {} nodes {} nps {} time {} pv {}",
        r.depth,
        r.seldepth,
        format_score(r.score),
        r.nodes,
        r.nodes as u128 * 1000 / ms,
        ms,
        pv.join(" ")
    )
}

fn worker(net: Option<Arc<Network>>, hash: usize) -> (Sender<Job>, JoinHandle<()>) {
    let (tx, rx) = mpsc::channel::<Job>();
    let handle = thread::spawn(move || {
        let mut searcher = Searcher::new(net, hash);
        for job in rx {
            match job {
                Job::NewGame => searcher.new_game(),
                Job::Configure(net, hash) => searcher = Searcher::new(net, hash),
                Job::Go(pos, game, limits, wait, control) => {
                    let (best, report) = searcher.search(&pos, &game, limits, Some(control.clone()), |r| {
                        println!("{}", info_line(r));
                    });
                    // UCI forbids bestmove while pondering or in infinite mode
                    // until the GUI says stop or ponderhit.
                    while (wait || control.ponder.load(Ordering::Acquire)) && !control.stop.load(Ordering::Acquire) {
                        thread::sleep(Duration::from_millis(1));
                    }
                    let ms = report.elapsed.as_millis().max(1);
                    if report.pv.first() != Some(&best) {
                        // A partly searched iteration changed the move.
                        println!("info depth {} score {} pv {best}", report.depth, format_score(report.score));
                    }
                    println!("info time {ms} nps {}", report.nodes as u128 * 1000 / ms);
                    println!("info nodes {}", report.nodes);
                    let ponder = report.pv.get(1).filter(|_| report.pv[0] == best);
                    match ponder {
                        Some(p) => println!("bestmove {best} ponder {p}"),
                        None => println!("bestmove {best}"),
                    }
                    io::stdout().flush().ok();
                }
            }
        }
    });
    (tx, handle)
}

fn parse_position(args: &[&str]) -> Result<(Position, Vec<u64>), String> {
    let split = args.iter().position(|s| *s == "moves").unwrap_or(args.len());
    let mut pos = match &args[..split] {
        ["startpos"] => Position::startpos(),
        ["fen", fields @ ..] => Position::from_fen(&fields.join(" "))?,
        _ => return Err("bad position command".into()),
    };
    let mut game = Vec::new();
    for text in args.get(split + 1..).unwrap_or_default() {
        let m = pos.parse_move(text).ok_or_else(|| format!("illegal move {text}"))?;
        game.push(pos.hash);
        pos = pos.make(m);
    }
    Ok((pos, game))
}

/// Turn `go` arguments into limits. Returns (limits, infinite, ponder).
fn parse_go(args: &[&str], pos: &Position, overhead: u64, features: u32) -> Result<(Limits, bool, bool), String> {
    let mut l = Limits {
        features,
        ..Limits::default()
    };
    let (mut clock, mut inc, mut moves_to_go) = (None, 0u64, None);
    let (mut infinite, mut ponder) = (false, false);
    let mut i = 0;
    while i < args.len() {
        let key = args[i];
        i += 1;
        match key {
            "infinite" => infinite = true,
            "ponder" => ponder = true,
            "searchmoves" => {
                let mut list = Vec::new();
                while let Some(m) = args.get(i).and_then(|t| pos.parse_move(t)) {
                    list.push(m);
                    i += 1;
                }
                l.root_moves = Some(list);
            }
            "wtime" | "btime" | "winc" | "binc" | "movestogo" | "movetime" | "nodes" | "depth" | "mate" => {
                let n = args
                    .get(i)
                    .ok_or("missing go value")?
                    .parse::<i64>()
                    .map_err(|_| "invalid go value")?
                    .max(0) as u64;
                i += 1;
                let white = pos.side == crate::position::WHITE;
                match key {
                    "nodes" => {
                        l.nodes = n.max(1);
                        l.soft_nodes = l.nodes;
                    }
                    "depth" => l.depth = (n as i32).clamp(1, l.depth),
                    "mate" => l.depth = (2 * n as i32).clamp(1, l.depth),
                    "movestogo" => moves_to_go = Some(n.max(1)),
                    "movetime" => {
                        let t = Duration::from_millis(n.saturating_sub(overhead).max(1));
                        l.hard_time = Some(t);
                        l.soft_time = Some(t);
                    }
                    "wtime" if white => clock = Some(n),
                    "btime" if !white => clock = Some(n),
                    "winc" if white => inc = n,
                    "binc" if !white => inc = n,
                    _ => {}
                }
            }
            _ => {}
        }
    }
    if let Some(time) = clock {
        // Plan to spend about a thirtieth of the clock plus most of the
        // increment, never more than a third of what remains.
        let left = time.saturating_sub(overhead).max(1);
        let base = left / moves_to_go.map_or(30, |m| m.min(30) + 1) + inc * 3 / 4;
        let hard = (base * 3).min(left / 3).max(1);
        let soft = (base * 6 / 10).min(hard).max(1);
        l.soft_time = Some(Duration::from_millis(soft));
        l.hard_time = Some(Duration::from_millis(hard));
    }
    if infinite {
        l.soft_time = None;
        l.hard_time = None;
    }
    Ok((l, infinite, ponder))
}

pub fn run() -> Result<(), String> {
    let builtin = builtin_network();
    let mut net = builtin.clone();
    let mut hash = 16;
    let mut overhead = 20;
    let mut features = engine::ALL;
    let (jobs, handle) = worker(net.clone(), hash);
    let mut pos = Position::startpos();
    let mut game = Vec::new();
    let mut control: Option<Arc<Control>> = None;
    let mut go_started = Instant::now();
    let stop = |control: &Option<Arc<Control>>| {
        if let Some(c) = control {
            c.ponder.store(false, Ordering::Release);
            c.stop.store(true, Ordering::Release);
        }
    };
    for line in io::stdin().lock().lines() {
        let line = line.map_err(|e| e.to_string())?;
        let tokens: Vec<_> = line.split_whitespace().collect();
        let Some((&cmd, args)) = tokens.split_first() else {
            continue;
        };
        match cmd {
            "uci" => {
                println!("id name {}", include_str!("../engine-name.txt").trim());
                println!("id author Local project");
                println!("option name Hash type spin default 16 min 1 max 1024");
                println!("option name EvalFile type string default builtin");
                println!("option name SearchFeatures type spin default {} min 0 max {}", engine::ALL, engine::ALL);
                println!("option name Move Overhead type spin default 20 min 0 max 5000");
                println!("option name Ponder type check default false");
                println!("uciok");
            }
            "isready" => println!("readyok"),
            "debug" | "register" => {}
            "quit" => break,
            "stop" => stop(&control),
            "ponderhit" => {
                if let Some(c) = &control {
                    // The clock starts now: the time spent pondering was free.
                    c.origin_ms.store(go_started.elapsed().as_millis() as u64, Ordering::Relaxed);
                    c.ponder.store(false, Ordering::Release);
                }
            }
            "ucinewgame" => {
                stop(&control);
                jobs.send(Job::NewGame).ok();
            }
            "position" => match parse_position(args) {
                Ok((p, g)) => {
                    pos = p;
                    game = g;
                }
                Err(e) => println!("info string {e}"),
            },
            "setoption" => {
                let text = args.join(" ");
                let Some(rest) = text.strip_prefix("name ") else { continue };
                let (name, value) = rest.split_once(" value ").unwrap_or((rest, ""));
                match name.to_ascii_lowercase().as_str() {
                    "hash" => hash = value.parse::<usize>().unwrap_or(hash).clamp(1, 1024),
                    "move overhead" => overhead = value.parse().unwrap_or(overhead),
                    "searchfeatures" => features = value.parse::<u32>().unwrap_or(features) & engine::ALL,
                    "evalfile" => {
                        net = match value {
                            "builtin" | "" => builtin.clone(),
                            "material" => None,
                            path => match Network::load(Path::new(path)) {
                                Ok(n) => Some(Arc::new(n)),
                                Err(e) => {
                                    println!("info string invalid EvalFile {e}");
                                    net
                                }
                            },
                        }
                    }
                    _ => continue,
                }
                stop(&control);
                jobs.send(Job::Configure(net.clone(), hash)).ok();
            }
            "go" => {
                stop(&control);
                let (limits, infinite, ponder) = match parse_go(args, &pos, overhead, features) {
                    Ok(x) => x,
                    Err(e) => {
                        println!("info string {e}");
                        continue;
                    }
                };
                let c = Arc::new(Control::default());
                c.ponder.store(ponder, Ordering::Release);
                control = Some(c.clone());
                go_started = Instant::now();
                jobs.send(Job::Go(pos, game.clone(), limits, infinite, c)).ok();
            }
            _ => println!("info string unknown command {cmd}"),
        }
        io::stdout().flush().ok();
    }
    stop(&control);
    drop(jobs);
    handle.join().map_err(|_| "search thread panicked")?;
    Ok(())
}

mod attacks;
mod board;
mod champion;
mod datagen;
mod engine;
mod eval;
mod game;
mod nnue;
mod position;
mod relay;
mod replay;
mod uci;

use position::Position;
use std::path::Path;
use std::sync::Arc;

fn network(path: &str) -> Result<Option<Arc<nnue::Network>>, String> {
    Ok(match path {
        "material" => None,
        "builtin" => uci::builtin_network(),
        p => Some(Arc::new(nnue::Network::load(Path::new(p))?)),
    })
}

fn flag<T: std::str::FromStr>(args: &[String], name: &str, default: T) -> Result<T, String> {
    match args.iter().position(|a| a == name) {
        Some(i) => args
            .get(i + 1)
            .and_then(|v| v.parse().ok())
            .ok_or_else(|| format!("bad value for {name}")),
        None => Ok(default),
    }
}

// Fixed positions for speed measurements: every tenth row of the perft suite.
fn bench_positions() -> Vec<String> {
    include_str!("../fixtures/perftsuite.epd")
        .lines()
        .step_by(10)
        .map(|l| l.split(';').next().unwrap().trim().to_string())
        .collect()
}

fn bench(args: &[String]) -> Result<(), String> {
    let net = network(&flag(args, "--net", "builtin".to_string())?)?;
    let depth = flag(args, "--depth", 0i32)?;
    let movetime = flag(args, "--movetime", 0u64)?;
    let features = flag(args, "--features", engine::ALL)?;
    let mut searcher = engine::Searcher::new(net, 16);
    let (mut nodes, mut seconds, mut depths) = (0u64, 0f64, 0i64);
    let positions = bench_positions();
    for fen in &positions {
        let pos = Position::from_fen(fen)?;
        searcher.new_game();
        let mut limits = engine::Limits { features, ..Default::default() };
        if depth > 0 {
            limits.depth = depth;
        }
        if movetime > 0 {
            let t = std::time::Duration::from_millis(movetime);
            limits.soft_time = Some(t);
            limits.hard_time = Some(t);
        }
        let (best, r) = searcher.search(&pos, &[], limits, None, |_| {});
        println!("{fen}\tbest {best}\tdepth {}\tnodes {}\tms {}", r.depth, r.nodes, r.elapsed.as_millis());
        nodes += r.nodes;
        seconds += r.elapsed.as_secs_f64();
        depths += i64::from(r.depth);
    }
    println!(
        "bench positions {} nodes {nodes} seconds {seconds:.3} nps {:.0} mean-depth {:.2}",
        positions.len(),
        nodes as f64 / seconds,
        depths as f64 / positions.len() as f64
    );
    Ok(())
}

/// Every published count in an EPD perft file, rows shared out over threads.
/// Prints: row, depth, expected, counted.
fn perft_suite(path: &str, threads: usize) -> Result<(), String> {
    let text = std::fs::read_to_string(path).map_err(|e| e.to_string())?;
    let rows: Vec<(usize, Position, Vec<(u32, u64)>)> = text
        .lines()
        .enumerate()
        .map(|(i, line)| {
            let mut parts = line.split(';');
            let pos = Position::from_fen(parts.next().unwrap().trim())?;
            let targets = parts
                .map(|t| {
                    let (d, n) = t.trim().split_once(' ').ok_or("bad target")?;
                    Ok((d[1..].parse().map_err(|_| "bad depth")?, n.parse().map_err(|_| "bad count")?))
                })
                .collect::<Result<_, String>>()?;
            Ok((i + 1, pos, targets))
        })
        .collect::<Result<_, String>>()?;
    let next = std::sync::atomic::AtomicUsize::new(0);
    let out = std::sync::Mutex::new(Vec::new());
    std::thread::scope(|s| {
        for _ in 0..threads {
            s.spawn(|| loop {
                let i = next.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
                let Some((row, pos, targets)) = rows.get(i) else { break };
                for &(depth, expected) in targets {
                    let counted = pos.perft(depth);
                    out.lock().unwrap().push((*row, depth, expected, counted));
                }
            });
        }
    });
    let mut out = out.into_inner().unwrap();
    out.sort();
    for (row, depth, expected, counted) in out {
        println!("{row},{depth},{expected},{counted}");
    }
    Ok(())
}

fn run() -> Result<(), String> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let strs: Vec<&str> = args.iter().map(String::as_str).collect();
    match strs.as_slice() {
        [] => uci::run()?,
        ["bench", ..] => bench(&args[1..])?,
        ["datagen", ..] => {
            let a = &args[1..];
            datagen::run(datagen::Config {
                net: network(&flag(a, "--net", "builtin".to_string())?)?,
                out: flag(a, "--out", String::new())?.into(),
                nodes: flag(a, "--nodes", 5000)?,
                chunks: flag(a, "--chunks", 1)?,
                games: flag(a, "--games", 64)?,
                threads: flag(a, "--threads", 1)?,
                seed: flag(a, "--seed", 1)?,
            })?
        }
        ["perft", depth, fen] => {
            let depth: u32 = depth.parse().map_err(|_| "bad depth")?;
            println!("{}", Position::from_fen(fen)?.perft(depth));
        }
        ["eval-records", net, path, count] => {
            let net = nnue::Network::load(Path::new(net))?;
            let bytes = std::fs::read(path).map_err(|e| e.to_string())?;
            let mut accs = nnue::Accumulators::new(&net, 1);
            for rec in bytes.chunks_exact(datagen::RECORD_BYTES).take(count.parse().map_err(|_| "bad count")?) {
                let pos = datagen::unpack(rec)?;
                accs.refresh(&net, &pos, 0);
                println!("{}	{}", accs.evaluate(&net, &pos, 0), pos.to_fen());
            }
        }
        ["perft-suite", path, threads] => perft_suite(path, threads.parse().map_err(|_| "bad threads")?)?,
        ["divide", depth, fen, skip @ ..] => {
            let depth: u32 = depth.parse().ok().filter(|d| *d > 0).ok_or("expected a positive depth")?;
            for (m, child) in Position::from_fen(fen)?.legal_moves() {
                let name = m.to_string();
                if !skip.contains(&name.as_str()) {
                    println!("{name} {}", child.perft(depth - 1));
                }
            }
        }
        // Older tools: the 0x88 board replays and checks the earlier corpora,
        // and an independent second move generator for cross-checks.
        ["legacy-perft", depth, fen] => {
            let depth = depth.parse::<u8>().map_err(|_| "bad depth")?;
            println!("{}", board::Board::from_fen(fen)?.perft(depth));
        }
        ["verify-games"] => replay::verify_games()?,
        ["relay", path] => relay::run(path).map_err(|e| e.to_string())?,
        ["replay", fen, moves @ ..] => {
            let mut b = board::Board::from_fen(fen)?;
            for step in std::iter::once(None).chain(moves.iter().map(Some)) {
                if let Some(m) = step {
                    b = b.play(m)?;
                }
                println!("{}", replay::frame(&b));
            }
        }
        ["evaluate", net, fen] => {
            let b = board::Board::from_fen(fen)?;
            let n = eval::Network::load(Path::new(net))?;
            println!("{}", eval::Acc::new(&b, Some(&n)).score(Some(&n), b.side));
        }
        _ => return Err("usage: chess-engine [bench|datagen|perft|divide|...]".into()),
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

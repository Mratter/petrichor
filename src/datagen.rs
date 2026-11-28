// Self-play data generation. The engine plays itself from openings made of a
// few uniformly random moves, and records quiet positions with its search
// score and, once the game ends, its result. Work is split into numbered
// chunks; a finished chunk is renamed into place, so an interrupted run
// resumes by skipping the chunks that exist.
use crate::engine::{Limits, MATE_BOUND, Searcher};
use crate::nnue::Network;
use crate::position::{Move, Position, WHITE};
use std::collections::HashMap;
use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::time::Instant;

pub const RECORD_BYTES: usize = 32;

pub struct Config {
    pub net: Option<Arc<Network>>,
    pub out: PathBuf,
    pub nodes: u64,
    pub chunks: usize,
    pub games: usize,
    pub threads: usize,
    pub seed: u64,
}

struct Rng(u64);
impl Rng {
    fn next(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9e37_79b9_7f4a_7c15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
        z ^ (z >> 31)
    }
    fn below(&mut self, n: usize) -> usize {
        (self.next() % n as u64) as usize
    }
}

/// 32 bytes: occupancy, one nibble per occupied square (in square order),
/// White's score, result (0 Black won, 1 draw, 2 White won), side to move,
/// ply, and the move the search chose.
pub fn pack(pos: &Position, score_white: i16, result: u8, ply: u16, best: Move) -> [u8; RECORD_BYTES] {
    let mut out = [0u8; RECORD_BYTES];
    let occ = pos.occupied();
    out[..8].copy_from_slice(&occ.to_le_bytes());
    let mut bits = occ;
    let mut i = 0;
    while bits != 0 {
        let sq = bits.trailing_zeros() as usize;
        bits &= bits - 1;
        out[8 + i / 2] |= pos.board[sq] << (4 * (i % 2));
        i += 1;
    }
    out[24..26].copy_from_slice(&score_white.to_le_bytes());
    out[26] = result;
    out[27] = pos.side as u8;
    out[28..30].copy_from_slice(&ply.to_le_bytes());
    out[30..32].copy_from_slice(&best.0.to_le_bytes());
    out
}

/// Rebuild a position from a record (castling and en passant are not stored).
pub fn unpack(rec: &[u8]) -> Result<Position, String> {
    let occ = u64::from_le_bytes(rec[..8].try_into().unwrap());
    let mut board = [b'.'; 64];
    for (i, sq) in crate::attacks::Squares(occ).enumerate() {
        board[sq] = b"PNBRQKpnbrqk"[usize::from(rec[8 + i / 2] >> (4 * (i % 2)) & 15)];
    }
    let mut fen = String::new();
    for rank in (0..8).rev() {
        let row: String = board[rank * 8..rank * 8 + 8].iter().map(|&c| c as char).collect();
        let mut gap = 0;
        for c in row.chars() {
            if c == '.' {
                gap += 1;
            } else {
                if gap > 0 {
                    fen += &gap.to_string();
                }
                gap = 0;
                fen.push(c);
            }
        }
        if gap > 0 {
            fen += &gap.to_string();
        }
        if rank > 0 {
            fen.push('/');
        }
    }
    fen += if rec[27] == 0 { " w - - 0 1" } else { " b - - 0 1" };
    Position::from_fen(&fen)
}

struct Game {
    opening: Vec<Move>,
    moves: Vec<Move>,
    result: u8,
    reason: &'static str,
    samples: Vec<(Position, i16, u16, Move)>,
}

fn opening(rng: &mut Rng, searcher: &mut Searcher) -> (Position, Vec<u64>, Vec<Move>) {
    loop {
        let mut pos = Position::startpos();
        let mut hashes = Vec::new();
        let mut moves = Vec::new();
        let plies = 8 + rng.below(2);
        let mut ok = true;
        for _ in 0..plies {
            let legal = pos.legal_moves();
            if legal.is_empty() {
                ok = false;
                break;
            }
            let (m, next) = legal[rng.below(legal.len())];
            hashes.push(pos.hash);
            moves.push(m);
            pos = next;
        }
        if !ok || !pos.has_legal_move() {
            continue;
        }
        // Skip openings that random moves have already decided.
        searcher.new_game();
        let limits = Limits {
            soft_nodes: 2000,
            nodes: 20000,
            ..Limits::default()
        };
        let (_, report) = searcher.search(&pos, &hashes, limits, None, |_| {});
        if report.score.abs() <= 300 {
            return (pos, hashes, moves);
        }
    }
}

fn play(rng: &mut Rng, searcher: &mut Searcher, nodes: u64) -> Game {
    let (mut pos, mut hashes, opening) = opening(rng, searcher);
    searcher.new_game();
    let mut seen: HashMap<u64, u32> = HashMap::new();
    for &h in &hashes {
        *seen.entry(h).or_default() += 1;
    }
    let mut moves = Vec::new();
    let mut samples = Vec::new();
    let (mut win_run, mut draw_run) = (0, 0);
    let (result, reason) = loop {
        let ply = moves.len();
        if !pos.has_legal_move() {
            break if pos.in_check() {
                (if pos.side == WHITE { 0 } else { 2 }, "mate")
            } else {
                (1, "stalemate")
            };
        }
        if pos.halfmove >= 100 {
            break (1, "fifty-moves");
        }
        if pos.insufficient_material() {
            break (1, "material");
        }
        if seen.get(&pos.hash).copied().unwrap_or(0) >= 2 {
            break (1, "repetition");
        }
        if ply >= 400 {
            break (1, "length");
        }
        let limits = Limits {
            soft_nodes: nodes,
            nodes: nodes * 4,
            ..Limits::default()
        };
        let (best, report) = searcher.search(&pos, &hashes, limits, None, |_| {});
        let white = if pos.side == WHITE { report.score } else { -report.score };
        // Adjudicate games that are clearly decided or clearly dead.
        win_run = if white.abs() >= 2500 { win_run + 1 } else { 0 };
        draw_run = if ply >= 80 && white.abs() <= 10 { draw_run + 1 } else { 0 };
        if win_run >= 6 {
            break (if white > 0 { 2 } else { 0 }, "adjudicated-win");
        }
        if draw_run >= 12 {
            break (1, "adjudicated-draw");
        }
        if !pos.in_check() && !pos.is_noisy(best) && report.score.abs() < MATE_BOUND {
            samples.push((pos, white as i16, (opening.len() + ply) as u16, best));
        }
        *seen.entry(pos.hash).or_default() += 1;
        hashes.push(pos.hash);
        moves.push(best);
        pos = pos.make(best);
    };
    Game {
        opening,
        moves,
        result,
        reason,
        samples,
    }
}

fn write_chunk(cfg: &Config, index: usize, searcher: &mut Searcher) -> std::io::Result<(usize, usize)> {
    let mut rng = Rng(cfg.seed ^ (index as u64).wrapping_mul(0xd134_2543_de82_ef95));
    let mut records = Vec::new();
    let mut text = String::new();
    for _ in 0..cfg.games {
        let g = play(&mut rng, searcher, cfg.nodes);
        for (pos, score, ply, best) in &g.samples {
            records.extend_from_slice(&pack(pos, *score, g.result, *ply, *best));
        }
        let line = |ms: &[Move]| ms.iter().map(Move::to_string).collect::<Vec<_>>().join(" ");
        text += &format!(
            "{}\t{}\t{}\t{}\n",
            line(&g.opening),
            line(&g.moves),
            ["0-1", "1/2-1/2", "1-0"][g.result as usize],
            g.reason
        );
    }
    let base = cfg.out.join(format!("chunk-{index:05}"));
    let tmp = base.with_extension("tmp");
    fs::write(&tmp, &records)?;
    fs::write(base.with_extension("txt"), text)?;
    fs::rename(&tmp, base.with_extension("bin"))?;
    Ok((cfg.games, records.len() / RECORD_BYTES))
}

pub fn run(cfg: Config) -> Result<(), String> {
    fs::create_dir_all(&cfg.out).map_err(|e| e.to_string())?;
    let next = AtomicUsize::new(0);
    let start = Instant::now();
    let done = AtomicUsize::new(0);
    std::thread::scope(|scope| {
        for _ in 0..cfg.threads {
            scope.spawn(|| {
                let mut searcher = Searcher::new(cfg.net.clone(), 8);
                loop {
                    let index = next.fetch_add(1, Ordering::Relaxed);
                    if index >= cfg.chunks {
                        break;
                    }
                    if chunk_done(&cfg.out, index) {
                        continue;
                    }
                    let t = Instant::now();
                    match write_chunk(&cfg, index, &mut searcher) {
                        Ok((games, positions)) => {
                            let total = done.fetch_add(1, Ordering::Relaxed) + 1;
                            let line = format!(
                                "chunk {index} games {games} positions {positions} seconds {:.1} done-this-run {total} elapsed {:.0}\n",
                                t.elapsed().as_secs_f64(),
                                start.elapsed().as_secs_f64()
                            );
                            print!("{line}");
                            std::io::stdout().flush().ok();
                        }
                        Err(e) => {
                            eprintln!("chunk {index} failed: {e}");
                            std::process::exit(1);
                        }
                    }
                }
            });
        }
    });
    Ok(())
}

fn chunk_done(dir: &Path, index: usize) -> bool {
    dir.join(format!("chunk-{index:05}.bin")).exists()
}

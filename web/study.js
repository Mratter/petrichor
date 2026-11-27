const el = id => document.getElementById(id);
const glyph = {K:"♔",Q:"♕",R:"♖",B:"♗",N:"♘",P:"♙",k:"♚",q:"♛",r:"♜",b:"♝",n:"♞",p:"♟",".":""};
function node(tag, className, text) {
    const result = document.createElement(tag);
    result.className = className;
    result.textContent = text;
    return result;
}
if (study.curve.length) {
    const first = study.curve[0];
    el("method").textContent = `Score against material at ${first.nodes} nodes per move. The center line marks 50%. Each bar spans a 95% opening-pair interval.`;
}
for (const row of study.curve) {
    const entry = node("div","chart-row","");
    entry.append(node("strong","",row.title));
    const track = node("div","track","");
    const interval = node("span","interval","");
    interval.style.left = row.score_interval[0]*100+"%";
    interval.style.width = (row.score_interval[1]-row.score_interval[0])*100+"%";
    const mark = node("span","mark","");
    mark.style.left = row.mean*100+"%";
    track.append(interval,mark);
    const delta = row.elo === null ? `≤ ${Math.round(row.interval[1])} Elo (upper limit)` : `${Math.round(row.elo)} Elo [${Math.round(row.interval[0])}, ${Math.round(row.interval[1])}]`;
    entry.append(track,node("span","metric",`${(100*row.mean).toFixed(1)}% · ${row.games} games · ${delta}`));
    el("curve").append(entry);
}
for (const [i,g] of study.games.entries()) {
    const option = node("option","",g.title);
    option.value = i;
    el("game").append(option);
}
function show() {
    const game = study.games[Number(el("game").value)];
    if (!game) return;
    const ply = Number(el("ply").value);
    const move = game.moves[ply-1] || "";
    el("ply").max = game.moves.length;
    el("board").replaceChildren();
    for (let rank=7;rank>=0;rank--) {
        for (let file=0;file<8;file++) {
            const coord = "abcdefgh"[file]+(rank+1);
            const cell = node("span","square"+((file+rank)%2===0?" dark":""),glyph[game.frames[ply][rank*8+file]]);
            if (move.slice(0,2)===coord || move.slice(2,4)===coord) cell.classList.add("last");
            if (file===0 || rank===0) cell.append(node("small","",coord));
            el("board").append(cell);
        }
    }
    const status = ply===0 ? "Opening position" : `Ply ${ply} of ${game.moves.length} · ${move}`;
    el("result").textContent = "Final score "+game.result;
    el("position").textContent = status;
    el("board").setAttribute("aria-label",game.title+", "+status);
    el("prev").disabled = ply===0;
    el("next").disabled = ply===game.moves.length;
}
el("game").onchange = () => {el("ply").value=0;show();};
el("prev").onclick = () => {el("ply").stepDown();show();};
el("next").onclick = () => {el("ply").stepUp();show();};
el("ply").oninput = show;
show();


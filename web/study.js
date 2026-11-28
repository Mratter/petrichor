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
    el("method").textContent = `Elo relative to material at ${first.nodes} nodes per move. Both players use the same search. Whiskers show 95% opening-pair intervals. An arrow marks an interval that extends beyond the plot. The rows below give its full extent.`;
}
for (const row of study.curve) {
    const entry = node("div","chart-row","");
    entry.append(node("strong","",row.title));
    const [lo,hi] = row.interval;
    let delta;
    if (row.elo === null) {
        delta = row.mean === 1 ? "≥ "+Math.round(lo)+" Elo" : "≤ "+Math.round(hi)+" Elo";
    } else {
        delta = Math.round(row.elo)+" Elo ["+Math.round(lo)+", "+Math.round(hi)+"]";
    }
    const [wins,draws,losses] = row.wdl;
    entry.append(node("span","score",wins+" wins · "+draws+" draws · "+losses+" losses"),
                 node("span","metric",delta));
    el("curve").append(entry);
}
if (study.ratings?.length) {
    const r = study.ratings.at(-1);
    const limit = (v, fallback) => v === null ? fallback : Math.round(v);
    el("estimate").textContent = `${limit(r.estimate,"Unbounded")} Elo on the CCRL Blitz scale (95% interval ${limit(r.interval[0],"−∞")} to ${limit(r.interval[1],"+∞")}).`;
    el("opponents").textContent = `${r.games} local games at ${r.tc} seconds against ${r.opponents.join(", ")}. The estimate assumes their published ratings. Different clocks and hardware can shift it.`;
    el("timed").hidden = false;
}
if (study.v2) {
    const v = study.v2;
    if (v.rating) {
        const r = v.rating;
        el("v2-rating").textContent = `${r.rating} Elo on the CCRL Blitz scale (95% interval ${r.interval95[0]} to ${r.interval95[1]}), from ${r.games} games at ${r.tc} seconds on ${r.openings} openings.`;
        el("v2-opponents").textContent = "Opponents: " + Object.values(r.opponents).map(o => `${o.name} (${o.ccrl_blitz}): ${Math.round(100*o.score)}%`).join(", ") + `. Mean CPU load ${r.cpu_load_mean}%. The local clock and hardware differ from CCRL's.`;
    }
    el("v2-method").textContent = "Each generation against the material counter, both with the full search at 20,000 nodes per move. Elo with Fastchess's 95% error.";
    for (const row of v.curve) {
        const entry = node("div","chart-row","");
        entry.append(node("strong","",`${row.title} (${row.hidden} hidden, ${row.positions.toLocaleString()} positions)`));
        const [wins,draws,losses] = row.wdl;
        entry.append(node("span","score",wins+" wins · "+draws+" draws · "+losses+" losses"),
                     node("span","metric",row.elo === null ? "no points against material" : `${row.elo > 0 ? "+" : ""}${Math.round(row.elo)} ± ${Math.round(row.error)} Elo`));
        el("v2-curve").append(entry);
    }
    el("v2").hidden = false;
    study.games = [...(v.games || []), ...study.games];
}
for (const [i,g] of study.games.entries()) {
    const option = node("option","",g.title);
    option.value = i;
    el("game").append(option);
}
el("game").selectedIndex = study.v2?.games?.length ? 0 : study.games.length-1;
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
    el("result").textContent = `${game.termination} after ${game.moves.length} plies from the test position (${game.result}).`;
    el("record").href = game.source;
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


function drawRatings() {
    const canvas = el("rating-plot");
    const width = canvas.clientWidth;
    const height = 260;
    const scale = window.devicePixelRatio || 1;
    canvas.width = Math.round(width*scale);
    canvas.height = Math.round(height*scale);
    const ctx = canvas.getContext("2d");
    ctx.scale(scale,scale);
    const ticks = study.curve.flatMap(row => row.interval.filter(Number.isFinite));
    const centers = study.curve.map(row => row.elo ?? row.interval.find(Number.isFinite));
    const low = Math.floor(Math.max(Math.min(...ticks,0)-70,Math.min(...centers,0)-200)/100)*100;
    const high = Math.ceil(Math.min(Math.max(...ticks,0)+50,Math.max(...centers,0)+200)/100)*100;
    const generation = row => Number(row.candidate.match(/^g(\d+)/)[1]);
    const maxGen = Math.max(1,...study.curve.map(generation));
    const x = g => 54 + (width-88)*g/maxGen;
    const y = v => 15 + (high-v)/(high-low)*(height-55);
    function line(x1,y1,x2,y2) {
        ctx.beginPath();
        ctx.moveTo(x1,y1);
        ctx.lineTo(x2,y2);
        ctx.stroke();
    }
    ctx.font='12px Consolas, monospace';
    ctx.textAlign='right';
    for (let v=low;v<=high;v+=100) {
        ctx.strokeStyle=v===0?'#465d51':'#c4c8bc';
        ctx.lineWidth=v===0?1.5:0.6;
        line(44,y(v),width-18,y(v));
        ctx.fillStyle='#24372f';
        if (v%200===0) ctx.fillText(String(v),39,y(v)+4);
    }
    ctx.textAlign='center';
    for (let g=0;g<=maxGen;g++) ctx.fillText("Gen "+g,x(g),height-12);
    for (const enhanced of [false,true]) {
        const color=enhanced?'#934220':'#316453';
        const points=study.curve.filter(r=>r.candidate.endsWith('-q')===enhanced)
                               .sort((a,b)=>generation(a)-generation(b));
        ctx.fillStyle=ctx.strokeStyle=color;
        let previous=null;
        for (const row of points) {
            const px=x(generation(row))+(enhanced?4:-4);
            const [lo,hi]=row.interval;
            if (row.elo===null) {
                const down=lo===null;
                const bound=y(down?hi:lo);
                const end=bound+(down?18:-18);
                ctx.lineWidth=2;
                line(px,bound,px,end);
                line(px-4,bound,px+4,bound);
                line(px-4,end+(down?-5:5),px,end);
                line(px+4,end+(down?-5:5),px,end);
                continue;
            }
            const py=y(row.elo);
            if (previous) {ctx.lineWidth=2;line(previous[0],previous[1],px,py);}
            ctx.lineWidth=1.4;
            const bottom=y(Math.max(lo,low)), top=y(Math.min(hi,high));
            line(px,bottom,px,top);
            for (const [edge,arrow] of [[bottom,lo<low?-5:0],[top,hi>high?5:0]]) {
                line(px-4,edge+arrow,px,edge);
                line(px+4,edge+arrow,px,edge);
            }
            ctx.beginPath();ctx.arc(px,py,4,0,Math.PI*2);ctx.fill();
            previous=[px,py];
        }
    }
}
new ResizeObserver(drawRatings).observe(el("rating-plot"));


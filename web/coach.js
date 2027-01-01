"use strict";
// An animated demo figure, drawn in SVG. Each move blends between two poses.
// Point order: head, neck, hip, elbow1, hand1, elbow2, hand2, knee1, foot1, knee2, foot2.
const POSES = (() => {
  const p = (text) => text.split(" ").map((pair) => pair.split(",").map(Number));
  const stand = p("100,28 100,45 100,90 88,65 86,88 112,65 114,88 92,117 90,145 108,117 110,145");
  const side = p("100,28 100,45 100,90 101,66 102,88 99,66 98,88 102,117 102,145 98,117 98,145");
  const plank = p("48,82 62,90 112,108 62,118 62,145 68,118 68,145 140,124 168,143 136,126 164,145");
  const kneel = p("62,62 74,74 112,108 72,108 70,145 78,108 76,145 132,143 166,130 128,143 162,132");
  const lying = p("42,132 58,136 112,138 70,142 92,143 72,142 96,143 136,106 150,143 132,108 144,143");
  const prone = p("44,132 58,136 112,140 38,136 18,138 40,138 22,140 140,142 168,142 138,143 166,144");
  return {
    squat: [side, p("112,55 104,70 78,112 124,80 148,80 122,84 146,84 112,114 102,145 108,116 98,145")],
    lunge: [side, p("100,48 100,64 100,108 101,86 102,106 99,86 98,106 130,112 132,145 82,138 52,140")],
    pushup: [plank, p("48,112 62,118 112,124 82,124 62,145 86,126 68,145 140,134 168,143 136,136 164,145")],
    kneepush: [kneel, p("60,108 74,116 112,128 96,122 70,145 100,124 76,145 134,143 166,128 130,143 162,130")],
    wallpush: [p("112,36 108,52 88,94 132,58 160,56 130,62 160,62 82,120 72,145 78,120 68,145"), p("138,42 132,56 100,94 128,80 160,56 126,84 160,62 86,120 72,145 82,120 68,145")],
    plank: [p("48,110 62,116 112,122 66,145 40,145 72,145 46,145 140,132 168,143 136,134 164,145"), p("48,106 62,112 112,117 66,145 40,145 72,145 46,145 140,130 168,143 136,132 164,145")],
    sideplank: [p("52,80 66,92 112,120 68,145 44,145 68,66 70,40 140,132 170,144 138,134 166,145"), p("52,70 66,82 112,106 68,145 44,145 68,56 70,30 140,125 170,144 138,127 166,145")],
    bridge: [lying, p("42,132 58,136 106,104 70,142 92,143 72,142 96,143 136,98 150,143 132,100 144,143")],
    crunch: [lying, p("62,102 74,116 112,138 70,100 60,96 90,112 100,100 126,96 156,112 140,110 158,140")],
    deadbug: [p("42,132 58,136 112,138 60,108 62,80 64,108 68,80 114,108 142,108 108,110 136,112"), p("42,132 58,136 112,138 36,122 16,118 64,108 68,80 140,126 172,130 108,110 136,112")],
    birddog: [p("52,78 66,90 118,94 66,118 66,145 72,118 72,145 120,143 150,140 116,143 146,142"), p("52,78 66,90 118,94 40,86 16,84 72,118 72,145 148,92 178,88 116,143 146,142")],
    climber: [plank, p("48,82 62,90 112,104 62,118 62,145 68,118 68,145 78,120 96,143 136,126 164,145")],
    burpee: [p("100,18 100,35 100,80 88,18 84,2 112,18 116,2 94,108 92,138 106,108 108,138"), plank],
    jack: [stand, p("100,26 100,43 100,88 78,32 88,10 122,32 112,10 76,114 58,143 124,114 142,143")],
    curl: [stand, p("100,28 100,45 100,90 88,68 80,48 112,68 120,48 92,117 90,145 108,117 110,145")],
    press: [p("100,28 100,45 100,90 72,56 74,34 128,56 126,34 92,117 90,145 108,117 110,145"), p("100,28 100,45 100,90 84,24 90,2 116,24 110,2 92,117 90,145 108,117 110,145")],
    raise: [stand, p("100,28 100,45 100,90 72,47 46,46 128,47 154,46 92,117 90,145 108,117 110,145")],
    front: [side, p("100,28 100,45 100,90 124,48 150,46 122,52 148,50 102,117 102,145 98,117 98,145")],
    chest: [p("100,28 100,45 100,90 80,62 100,58 120,62 100,58 92,117 90,145 108,117 110,145"), p("100,28 100,45 100,90 70,50 46,52 130,50 154,52 92,117 90,145 108,117 110,145")],
    shrug: [stand, p("100,26 100,36 100,90 86,57 85,80 114,57 115,80 92,117 90,145 108,117 110,145")],
    circles: [p("100,28 100,45 100,90 72,38 48,28 128,38 152,28 92,117 90,145 108,117 110,145"), p("100,28 100,45 100,90 72,54 48,66 128,54 152,66 92,117 90,145 108,117 110,145")],
    wallslide: [p("100,28 100,45 100,90 72,58 74,32 128,58 126,32 92,117 90,145 108,117 110,145"), p("100,28 100,45 100,90 80,24 86,0 120,24 114,0 92,117 90,145 108,117 110,145")],
    triceps: [p("100,28 100,45 100,90 112,16 88,30 108,18 86,34 102,117 102,145 98,117 98,145"), p("100,28 100,45 100,90 108,16 108,-6 104,18 104,-4 102,117 102,145 98,117 98,145")],
    row: [p("140,56 128,68 86,94 128,92 130,116 122,92 124,116 98,118 92,145 94,120 86,145"), p("140,56 128,68 86,94 104,62 122,86 100,66 116,90 98,118 92,145 94,120 86,145")],
    hinge: [side, p("146,66 132,74 82,90 132,98 134,122 128,98 130,122 94,117 92,145 90,118 86,145")],
    calf: [side, p("100,16 100,33 100,78 101,54 102,76 99,54 98,76 102,106 102,136 98,106 98,136")],
    stepup: [p("100,28 100,45 100,90 112,64 120,84 90,66 84,86 128,90 130,118 98,117 98,145"), p("126,2 126,19 126,64 134,40 140,60 118,40 112,60 130,90 130,118 124,90 124,118")],
    superman: [prone, p("44,112 58,122 112,140 38,114 18,104 40,118 22,110 140,134 168,118 138,136 166,122")],
    bench: [p("42,116 58,120 112,122 62,138 60,106 70,138 68,106 134,110 140,145 130,112 134,145"), p("42,116 58,120 112,122 60,94 60,68 68,94 68,68 134,110 140,145 130,112 134,145")],
    pike: [p("66,108 72,94 110,52 58,120 50,145 64,120 58,145 134,98 156,145 130,100 150,145"), p("58,130 68,118 110,60 44,122 50,145 52,126 58,145 134,100 156,145 130,102 150,145")],
    handstand: [p("100,116 100,104 100,60 82,124 80,145 118,124 120,145 96,32 94,6 104,32 106,6"), p("100,140 100,126 100,82 74,126 80,145 126,126 120,145 96,54 94,28 104,54 106,28")],
  };
})();

// First matching word decides the move, so specific names come first.
const MOVES = [
  ["jumping jack", "jack"], ["burpee", "burpee"], ["mountain", "climber"], ["side plank", "sideplank"], ["shoulder tap", "climber"],
  ["plank", "plank"], ["bird dog", "birddog"], ["dead bug", "deadbug"], ["heel tap", "crunch"], ["crunch", "crunch"], ["dragon", "deadbug"],
  ["bridge", "bridge"], ["superman", "superman"], ["cobra", "superman"], ["prone", "superman"], ["snow angel", "superman"],
  ["handstand", "handstand"], ["pike", "pike"], ["wall push", "wallpush"], ["wall triceps", "wallpush"], ["wide-arm wall", "wallpush"],
  ["knee push", "kneepush"], ["kneeling push", "kneepush"], ["rollout", "kneepush"], ["push-up", "pushup"],
  ["bench", "bench"], ["floor press", "bench"], ["push press", "press"], ["standing chest", "chest"], ["pull-apart", "chest"],
  ["overhead triceps", "triceps"], ["kickback", "row"], ["lateral raise", "raise"], ["abduction", "raise"], ["calf", "calf"],
  ["overhead", "press"], ["arnold", "press"], ["press", "press"], ["wrist", "curl"], ["biceps", "curl"], ["curl", "curl"], ["shrug", "shrug"],
  ["circle", "circles"], ["wall slide", "wallslide"], ["row", "row"], ["deadlift", "hinge"], ["good morning", "hinge"],
  ["lunge", "lunge"], ["split squat", "lunge"], ["step-up", "stepup"], ["squat", "squat"],
];
const moveFor = (name) => (MOVES.find(([word]) => name.toLowerCase().includes(word)) || [null, "jack"])[1];

// Returns { node, play(name, minutes), stop() }.
function makeCoach(companionImage) {
  const NS = "http://www.w3.org/2000/svg";
  const make = (tag, attributes) => {
    const node = document.createElementNS(NS, tag);
    for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
    return node;
  };
  const picture = make("svg", { viewBox: "0 -14 200 170", class: "coach-figure", role: "img" });
  const limbs = [[1, 5, 6], [2, 9, 10], [1, 2], [1, 3, 4], [2, 7, 8]].map((points, i) => ({ points, line: make("polyline", { class: i < 2 ? "limb far" : "limb" }) }));
  const head = make("circle", { r: 13, class: "coach-head" });
  picture.append(make("line", { x1: 8, y1: 150, x2: 192, y2: 150, class: "floor" }), ...limbs.map((limb) => limb.line), head);

  const name = document.createElement("h2");
  const clock = document.createElement("p");
  clock.className = "muted";
  const toggle = document.createElement("button");
  toggle.type = "button";
  toggle.className = "btn";
  const buddy = document.createElement("div");
  buddy.className = "buddy";
  buddy.append(companionImage);
  const stage = document.createElement("div");
  stage.className = "coach-stage";
  stage.append(picture, buddy);
  const node = document.createElement("section");
  node.className = "card coach";
  node.append(name, stage, clock, toggle);

  let poses = POSES.jack, seconds = 0, left = 0, running = false, last = 0, phase = 0, frame = 0;
  function draw() {
    const blend = (1 - Math.cos(phase * Math.PI)) / 2;
    const points = poses[0].map(([x, y], i) => [x + (poses[1][i][0] - x) * blend, y + (poses[1][i][1] - y) * blend]);
    for (const limb of limbs) limb.line.setAttribute("points", limb.points.map((i) => points[i].join(",")).join(" "));
    head.setAttribute("cx", points[0][0]);
    head.setAttribute("cy", points[0][1]);
  }
  function label() {
    const rounded = Math.ceil(left);
    clock.textContent = left > 0 ? `${Math.floor(rounded / 60)}:${String(rounded % 60).padStart(2, "0")} left · rest whenever you need` : "Time's up. Lovely work!";
    toggle.textContent = running ? "Pause" : "Start together";
    buddy.classList.toggle("moving", running);
  }
  function tick(now) {
    if (!running || !node.isConnected) return;
    const gap = (now - last) / 1000;
    last = now;
    phase += gap;
    left = Math.max(0, left - gap);
    if (left === 0) running = false;
    draw();
    label();
    if (running) frame = requestAnimationFrame(tick);
  }
  function stop() {
    running = false;
    cancelAnimationFrame(frame);
    label();
  }
  function start() {
    if (left === 0) left = seconds;
    running = true;
    last = performance.now();
    frame = requestAnimationFrame(tick);
    label();
  }
  toggle.addEventListener("click", () => (running ? stop() : start()));
  return {
    node,
    stop,
    play(exercise, minutes, autostart) {
      stop();
      poses = POSES[moveFor(exercise)];
      seconds = left = minutes * 60;
      phase = 0;
      name.textContent = exercise;
      picture.setAttribute("aria-label", `Simple demo of ${exercise}`);
      draw();
      label();
      if (autostart) start();
    },
  };
}

"use client";

import { useEffect, useRef } from "react";
import { Car, RaceState, Track } from "@/lib/race";

type Point = { x: number; y: number };
type Motion = { from: Point; to: Point; at: number };

const UPDATE_MS = 100; // the server sends new positions 10 times a second
const PAD = 40;

function glide(m: Motion, now: number): Point {
  const t = Math.min(1, (now - m.at) / UPDATE_MS);
  return { x: m.from.x + (m.to.x - m.from.x) * t, y: m.from.y + (m.to.y - m.from.y) * t };
}

function bounds(track: Track) {
  const xs = [...track.x, ...track.pit_lane.map((p) => p[0])];
  const ys = [...track.y, ...track.pit_lane.map((p) => p[1])];
  return { minX: Math.min(...xs), maxX: Math.max(...xs), minY: Math.min(...ys), maxY: Math.max(...ys) };
}

function draw(canvas: HTMLCanvasElement, track: Track, box: ReturnType<typeof bounds>, state: RaceState, motion: Record<string, Motion>, driver: string) {
  const dpr = window.devicePixelRatio || 1;
  const width = canvas.clientWidth;
  const height = canvas.clientHeight;
  if (width <= 2 * PAD || height <= 2 * PAD) return;
  if (canvas.width !== Math.round(width * dpr) || canvas.height !== Math.round(height * dpr)) {
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
  }
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.fillStyle = "#000";
  ctx.fillRect(0, 0, width, height);
  if (state.rain.level > 0) {
    ctx.fillStyle = `rgba(37,99,235,${0.25 * state.rain.level})`;
    ctx.fillRect(0, 0, width, height);
  }

  // Fit the circuit into the panel, keeping its shape (map y points up, canvas y points down).
  const dx = box.maxX - box.minX, dy = box.maxY - box.minY;
  const fit = (w: number, h: number) => Math.min((width - 2 * PAD) / w, (height - 2 * PAD) / h);
  // Turn the map only if that noticeably improves the usable scale.
  const rotate = fit(dy, dx) > 1.12 * fit(dx, dy);
  const scale = rotate ? fit(dy, dx) : fit(dx, dy);
  const map = (x: number, y: number): Point => {
    const u = (x - (box.minX + dx / 2)) * scale;
    const v = (y - (box.minY + dy / 2)) * scale;
    return { x: width / 2 + (rotate ? -v : u), y: height / 2 - (rotate ? u : v) };
  };

  const stroke = (points: Point[], closed: boolean, color: string, lineWidth: number, dash: number[] = []) => {
    ctx.beginPath();
    points.forEach((p, i) => (i ? ctx.lineTo(p.x, p.y) : ctx.moveTo(p.x, p.y)));
    if (closed) ctx.closePath();
    ctx.setLineDash(dash);
    ctx.strokeStyle = color;
    ctx.lineWidth = lineWidth;
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    ctx.stroke();
    ctx.setLineDash([]);
  };

  const circuit = track.x.map((x, i) => map(x, track.y[i]));
  const pitLane = track.pit_lane.map(([x, y]) => map(x, y));

  // Pit lane (drawn first so the track sits on top where they join)
  stroke(pitLane, false, "rgba(245,158,11,0.35)", 14);
  stroke(pitLane, false, "#3a2a0a", 7);
  const garage = map(...track.pit_box);
  ctx.textAlign = "center";

  // Track surface, in the style of the F1-Telemetry-Analysis track map
  if (state.flag === "SAFETY_CAR" || state.flag === "VSC") stroke(circuit, true, "rgba(250,204,21,0.25)", 34);
  stroke(circuit, true, "#1c1c1c", 22);
  stroke(circuit, true, "#2e2e2e", 16);
  stroke(circuit, true, "#3c3c3c", 10);
  stroke(circuit, true, "rgba(255,255,255,0.18)", 1, [8, 10]);

  ctx.fillStyle = "#fbbf24";
  ctx.fillRect(garage.x - 3.5, garage.y - 3.5, 7, 7);
  const pitY = garage.y + (garage.y < height / 2 ? -24 : 24);
  stroke([garage, { x: garage.x, y: pitY }], false, "#fbbf24", 1);
  ctx.fillStyle = "#2c2009";
  ctx.fillRect(garage.x - 15, pitY - 8, 30, 16);
  ctx.fillStyle = "#fbbf24";
  ctx.font = "bold 10px system-ui, sans-serif";
  ctx.fillText("PIT", garage.x, pitY + 3);

  ctx.fillStyle = "rgba(255,255,255,0.64)";
  ctx.font = "bold 11px system-ui, sans-serif";
  const turns: Point[] = [{x: garage.x, y: pitY}];
  for (const corner of track.corners) {
    const p = map(corner.x, corner.y);
    if (turns.some(q => Math.abs(q.x - p.x) < 18 && Math.abs(q.y - p.y) < 14)) continue;
    turns.push(p);
    ctx.fillText(String(corner.number), p.x, p.y + 4);
  }

  // Finish line
  const [a, b] = [circuit[0], circuit[2]];
  const length = Math.hypot(b.x - a.x, b.y - a.y) || 1;
  const [nx, ny] = [(-(b.y - a.y) / length) * 12, ((b.x - a.x) / length) * 12];
  stroke([{ x: a.x + nx, y: a.y + ny }, { x: a.x - nx, y: a.y - ny }], false, "#fff", 3);

  // Crashed cars
  for (const crash of state.crashes) {
    const p = map(crash.x, crash.y);
    stroke([{ x: p.x - 8, y: p.y - 8 }, { x: p.x + 8, y: p.y + 8 }], false, "#ef4444", 4);
    stroke([{ x: p.x + 8, y: p.y - 8 }, { x: p.x - 8, y: p.y + 8 }], false, "#ef4444", 4);
    ctx.fillStyle = "#fca5a5";
    ctx.fillText(crash.code, p.x, p.y + 22);
  }

  // Safety car
  if (state.safety_car) {
    const p = map(...state.safety_car);
    ctx.fillStyle = "#facc15";
    ctx.fillRect(p.x - 16, p.y - 9, 32, 18);
    ctx.fillStyle = "#000";
    ctx.font = "bold 11px system-ui, sans-serif";
    ctx.fillText("SC", p.x, p.y + 4);
  }

  // Draw the selected car last so it stays visible in a pack.
  const now = performance.now();
  const cars = state.cars.filter((car: Car) => car.state !== "OUT").reverse()
    .sort((a, b) => Number(a.code === driver) - Number(b.code === driver));
  const labels: { car: Car; p: Point }[] = [];
  for (const car of cars) {
    const m = motion[car.code];
    const at = m ? glide(m, now) : { x: car.x, y: car.y };
    const p = map(at.x, at.y);
    if (car.in_pit) {
      ctx.beginPath();
      ctx.arc(p.x, p.y, 15, 0, Math.PI * 2);
      ctx.strokeStyle = "#f59e0b";
      ctx.lineWidth = 3;
      ctx.stroke();
    }
    if (car.plan_changed) {
      ctx.beginPath();
      ctx.arc(p.x, p.y, 20 + 3 * Math.sin(now / 150), 0, Math.PI * 2);
      ctx.strokeStyle = "rgba(239,68,68,0.9)";
      ctx.lineWidth = 2.5;
      ctx.stroke();
    }
    ctx.globalAlpha = car.state === "FINISHED" ? 0.5 : 1;
    ctx.shadowColor = car.color;
    ctx.shadowBlur = 12;
    ctx.beginPath();
    ctx.arc(p.x, p.y, 8, 0, Math.PI * 2);
    ctx.fillStyle = car.color;
    ctx.fill();
    ctx.shadowBlur = 0;
    ctx.lineWidth = 1.5;
    ctx.strokeStyle = "rgba(0,0,0,0.7)";
    ctx.stroke();
    if (car.code === driver) {
      ctx.beginPath();
      ctx.arc(p.x, p.y, 11, 0, Math.PI * 2);
      ctx.strokeStyle = "#fff";
      ctx.lineWidth = 2;
      ctx.stroke();
    }
    labels.unshift({ car, p });
    ctx.globalAlpha = 1;
  }

  // Reserve the focused label first. The grid can occupy only a few pixels.
  const used: Point[] = [{x: garage.x, y: pitY}];
  for (const { car, p } of labels) {
    if (!state.started && car.code !== driver) continue;
    const focus = car.code === driver;
    const slots = [[0, -23], [0, 24], [32, 0], [-32, 0], [38, -22], [-38, -22], [38, 22], [-38, 22]];
    const slot = slots.map(([x, y]) => ({ x: p.x + x, y: p.y + y })).find(candidate =>
      candidate.x > 19 && candidate.x < width - 19 && candidate.y > 11 && candidate.y < height - 11
      && used.every(q => Math.abs(q.x - candidate.x) >= 39 || Math.abs(q.y - candidate.y) >= 19)
      && labels.every(({p: q}) => Math.abs(q.x - candidate.x) >= 26 || Math.abs(q.y - candidate.y) >= 16)
    );
    if (!slot && !focus) continue;
    const at = slot ?? { x: p.x, y: p.y - 23 };
    used.push(at);
    stroke([p, at], false, car.color, 1);
    ctx.fillStyle = focus ? "#fff" : "#101010";
    ctx.fillRect(at.x - 17, at.y - 8, 34, 17);
    ctx.fillStyle = focus ? "#101010" : "#f5f5f5";
    ctx.font = "bold 11px system-ui, sans-serif";
    ctx.fillText(car.code, at.x, at.y + 4);
  }
}

function Legend() {
  const item = "flex items-center gap-2";
  return (
    <details className="absolute bottom-2 left-2 max-w-[94%] rounded-lg border border-white/10 bg-neutral-950/95 px-3 py-2 text-xs leading-6 text-neutral-300">
      <summary className="cursor-pointer font-semibold text-neutral-100">Map key</summary>
      <span className={item}><span className="h-3.5 w-3.5 rounded-full border-2 border-white" /> Selected driver</span>
      <span className={item}>
        <span className="h-3.5 w-3.5 rounded-full border-[3px] border-amber-400" /> In the pit lane, changing tyres
      </span>
      <span className={item}>
        <span className="h-3.5 w-3.5 rounded-full border-2 border-red-500" /> Strategist just changed this car&apos;s plan
      </span>
      <span className={item}>
        <span className="w-3.5 text-center font-black text-red-500">✕</span> Crashed car
      </span>
      <span className={item}>
        <span className="rounded-sm bg-yellow-400 px-1 text-[10px] font-bold text-black">SC</span> Safety car
      </span>
    </details>
  );
}

const BANNERS: Partial<Record<RaceState["flag"], [string, string]>> = {
  YELLOW: ["YELLOW FLAG", "A car has crashed: drivers slow down near it"],
  VSC: ["VIRTUAL SAFETY CAR", "Reduced speed. No passing. Pit loss reduced while the field slows."],
  SAFETY_CAR: ["SAFETY CAR", "Everyone slows down and follows in a line. No overtaking."],
  CHEQUERED: ["FINISH FLAG", "The race is ending"],
};

export default function TrackMap({ track, state, driver }: { track: Track; state: RaceState; driver: string }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const latest = useRef(state);
  const motion = useRef<Record<string, Motion>>({});

  // Remember where each car was drawn so it glides to its new position instead of jumping.
  useEffect(() => {
    const now = performance.now();
    for (const car of state.cars) {
      const m = motion.current[car.code];
      motion.current[car.code] = { from: m ? glide(m, now) : { x: car.x, y: car.y }, to: { x: car.x, y: car.y }, at: now };
    }
    latest.current = state;
  }, [state]);

  useEffect(() => {
    const box = bounds(track);
    let frame = requestAnimationFrame(function loop() {
      if (canvas.current) draw(canvas.current, track, box, latest.current, motion.current, driver);
      frame = requestAnimationFrame(loop);
    });
    return () => cancelAnimationFrame(frame);
  }, [track, driver]);

  const selected = state.cars.find(car => car.code === driver);
  const banner = state.over ? ["RACE OVER", "The final order is in the timing tower"] : BANNERS[state.flag];
  return (
    <section className="relative min-h-0 overflow-hidden rounded-xl border border-white/10 bg-black">
      <canvas ref={canvas} aria-label={"Circuit map, following " + driver} className="absolute inset-0 h-full w-full" />
      {banner && (
        <div className="absolute inset-x-2 top-2 rounded-md border border-yellow-400/50 bg-neutral-950/90 px-3 py-1.5 text-center text-xs text-yellow-200">
          <span className="font-black tracking-widest">{banner[0]}</span>
          <span className="ml-3 text-sm">{banner[1]}</span>
        </div>
      )}
      <Legend />
      {selected && <span className="pointer-events-none absolute bottom-3 right-3 rounded-md bg-neutral-950/90 px-2 py-1.5 text-xs font-bold tabular-nums">
        <span style={{ color: selected.color }}>{driver}</span> · {selected.state === "OUT" ? "Out" : "P" + selected.position + " · " + selected.gap}
      </span>}
    </section>
  );
}

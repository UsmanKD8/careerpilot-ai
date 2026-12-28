// Draw one hot-air balloon
function Balloon({ x, y, s }: { x: number; y: number; s: number }) {
  return (
    <g transform={"translate(" + x + " " + y + ") scale(" + s + ")"}>
      <g className="float">
        <path
          d="M-12 63l6 17H6l6-17M0 65v14"
          fill="none"
          stroke="#674738"
          strokeWidth="1.5"
        />
        <path fill="#834828" d="M-7 78h14l-2 10H-5z" />
        <path
          fill="#fff4cc"
          d="M-11 67C-16 50-48 30-48-3a48 44 0 0 1 96 0c0 33-32 53-37 70Z"
        />
        <path
          fill="url(#orange)"
          d="M-11 67C-16 50-48 30-48-3q1-42 48-44C-53-41-27 23-8 67zM11 67C16 50 48 30 48-3q-1-42-48-44C53-41 27 23 8 67zM-4 67C-10 25-22-45 0-47 22-45 10 25 4 67z"
        />
        <path
          fill="url(#shade)"
          d="M-11 67C-16 50-48 30-48-3a48 44 0 0 1 96 0c0 33-32 53-37 70Z"
        />
        <path fill="#993d1e" d="M-12 64h24l-2 6h-20z" />
      </g>
    </g>
  );
}
// Draw the sky background
export function Sky() {
  return (
    <svg
      className="sky"
      aria-hidden="true"
      viewBox="0 0 800 250"
      preserveAspectRatio="none"
    >
      <defs>
        <linearGradient id="air" x2="0" y2="1">
          <stop stopColor="#b2ded9" />
          <stop offset=".57" stopColor="#fff0ce" />
          <stop offset="1" stopColor="#ffe6a0" />
        </linearGradient>
        <linearGradient id="veil">
          <stop stopColor="#e2f3ea" />
          <stop offset=".4" stopColor="#e2f3ea" stopOpacity="0" />
        </linearGradient>
        <linearGradient id="orange" x2=".8" y2="1">
          <stop stopColor="#ffab4d" />
          <stop offset=".53" stopColor="#f56726" />
          <stop offset="1" stopColor="#c33815" />
        </linearGradient>
        <linearGradient id="shade">
          <stop stopColor="#fff2a3" stopOpacity=".25" />
          <stop offset=".42" stopColor="#ffae47" stopOpacity="0" />
          <stop offset="1" stopColor="#941f12" stopOpacity=".42" />
        </linearGradient>
        <linearGradient id="ridge" x2=".4" y2="1">
          <stop stopColor="#5eaaa0" />
          <stop offset="1" stopColor="#e4deb1" />
        </linearGradient>
        <path
          id="tree"
          d="M0 0l-4 16 2-1-5 13 3-1-6 14 8-2v6h4v-6l8 2-6-14 3 1-5-13 2 1z"
        />
        <filter id="grain">
          <feTurbulence
            type="fractalNoise"
            baseFrequency=".7"
            numOctaves="3"
            stitchTiles="stitch"
          />
        </filter>
      </defs>
      <path fill="url(#air)" d="M0 0h800v250H0z" />
      <circle cx="473" cy="119" r="54" fill="#fff9d8" />
      <g fill="#fffef0" opacity=".8">
        <path d="M120 94q30-6 58-5 15-26 34-16 24-48 65-2 25-6 39 13l85 10zM578 77l76-9q19-19 33-10 17-37 54-12 19 5 24 21l35 7v4zM321 49l36-5q9-17 28-11 19-29 44 4 15 0 24 8l38 4z" />
      </g>
      <path
        fill="#cfcead"
        d="M0 250V124l80-25 57 27 48-12 67 30 91-39 58 32 33-13 38 17 78-43 88 12 62-45 100 43v142"
      />
      <path
        fill="url(#ridge)"
        d="M0 250V135l102-22 31 14 43-14 39 19 17-3 57 27 34-7 42 12 66-18 39 10 84-28 61-33 26 12 52-19 107 39v126"
      />
      <path
        fill="#77b0a0"
        d="M0 250V159l74-22 58 7 44-18 31 13 36 3 91 38 65-8 72 5 54-14 76-5 99-48 37 6 63-24v158"
      />
      <path
        fill="#519787"
        d="M0 250v-68l131-8 40-11 71 3 130 32 94-11 97-15 64-35 32 3 63-21 78-16v147"
      />
      <path
        fill="#bdcf91"
        d="M0 250v-68q117-59 274-9t264 17q172-48 262-33v93"
      />
      <path fill="#78ae79" d="M0 250v-52q138-35 290-4t260-2q114-37 250-19v77" />
      <path
        fill="#ffe9ac"
        d="M462 188q65 1 12 10t-34 11q98 3 86 13t-57 28h-80q47-17 97-24t-44-13q-41-7 23-16t-3-9"
      />
      <path
        fill="#348373"
        d="M0 250v-51q145-52 298 1l136 50zM482 250q144-85 318-113v113"
      />
      {[0, 1, 2].map((n) => (
        <g key={n} fill={["#348373", "#206957", "#0c4c43"][n]}>
          {Array.from({ length: 100 }, (_, i) => {
            const x = 524 + i * 3,
              y = 245 - (x - 524) * 0.38 + 28 * n + Math.sin(i / 7) * 6,
              scale =
                (0.16 + (Math.cos(i * 33) + 1) * 0.17) *
                (1 + n * 0.55) *
                (1 + (i / 50) ** 2 * 0.5);
            return (
              <use
                key={i}
                href="#tree"
                transform={
                  "translate(" +
                  x +
                  " " +
                  (y - scale * 41) +
                  ") scale(" +
                  scale +
                  ")"
                }
              />
            );
          })}
          <path d={"M520 " + (247 + 28 * n) + "l280-106v130H520z"} />
        </g>
      ))}
      <path fill="#1b6c58" d="M89 250q102-71 231-24l76 24z" />
      {Array.from({ length: 58 }, (_, i) => (
        <use
          key={i}
          fill="#215f50"
          href="#tree"
          transform={
            "translate(" +
            (132 + i * 4) +
            " " +
            (209 + i * 0.7 + Math.sin(i) * 9) +
            ") scale(" +
            (0.25 + Math.cos(i * 5) * 0.21) +
            ")"
          }
        />
      ))}
      <g fill="none" stroke="#265958" strokeLinecap="round" strokeWidth="1.8">
        <path d="M400 84q9 0 12 6 4-7 13-8M439 68q6 0 9 4 2-6 8-6M376 73q5 0 7 4 1-5 7-5" />
      </g>
      <Balloon x={580} y={74} s={1} />
      <Balloon x={311} y={115} s={0.38} />
      <path filter="url(#grain)" opacity=".12" d="M0 0h800v250H0z" />
      <path fill="url(#veil)" d="M0 0h800v250H0z" />
    </svg>
  );
}

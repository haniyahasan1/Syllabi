// Decorative artwork for the Overview banner, from the Syllabi Figma template:
// a syllabus page and a calendar card floating over a dotted orbit.

export function HeroArt() {
  return (
    <svg className="hero-art" viewBox="0 0 460 260" fill="none" aria-hidden="true" focusable="false" preserveAspectRatio="xMidYMid slice">
      <defs>
        <pattern id="hero-dots" width="15" height="15" patternUnits="userSpaceOnUse">
          <circle cx="2" cy="2" r="1" fill="#ad92ed" opacity=".28" />
        </pattern>
        <radialGradient id="hero-fade">
          <stop stopColor="white" />
          <stop offset="1" stopColor="white" stopOpacity="0" />
        </radialGradient>
        <mask id="hero-dot-fade">
          <ellipse cx="272" cy="135" rx="235" ry="165" fill="url(#hero-fade)" />
        </mask>
        <linearGradient id="hero-paper" x1="5" y1="0" x2="102" y2="132" gradientUnits="userSpaceOnUse">
          <stop stopColor="#f0e8ff" />
          <stop offset="1" stopColor="#bba1fa" />
        </linearGradient>
        <linearGradient id="hero-cal" x1="0" y1="0" x2="75" y2="85" gradientUnits="userSpaceOnUse">
          <stop stopColor="#6946b1" />
          <stop offset="1" stopColor="#382163" />
        </linearGradient>
        <filter id="hero-shadow" x="-60%" y="-50%" width="230%" height="230%">
          <feDropShadow dx="0" dy="12" stdDeviation="13" floodColor="#160825" floodOpacity=".55" />
        </filter>
      </defs>
      <path fill="url(#hero-dots)" mask="url(#hero-dot-fade)" d="M0 0h460v260H0z" />
      <g transform="rotate(-21 256 131)" stroke="#a580ed">
        <ellipse cx="256" cy="131" rx="177" ry="60" opacity=".35" />
        <ellipse cx="256" cy="131" rx="146" ry="44" opacity=".25" strokeDasharray="4 6" />
        <ellipse cx="256" cy="131" rx="211" ry="84" opacity=".19" />
        <circle cx="82" cy="139" r="3.6" fill="#c8afff" stroke="none" />
        <circle cx="409" cy="161" r="3" fill="#ba9bff" stroke="none" />
      </g>
      <g transform="translate(186 60) rotate(-12 55 72)" filter="url(#hero-shadow)">
        <path d="M12 0h67l31 32v99c0 7-5 12-12 12H12c-7 0-12-5-12-12V12C0 5 5 0 12 0Z" fill="url(#hero-paper)" stroke="#f0e3ff" />
        <path d="M79 0v23c0 5 4 9 9 9h22" fill="#9470e7" />
        <rect x="17" y="42" width="43" height="21" rx="6" fill="#7954c5" />
        <text x="38.5" y="56.5" textAnchor="middle" fill="white" fontSize="11" fontWeight="700" fontFamily="sans-serif" letterSpacing="1">
          PDF
        </text>
        <path d="M20 80h66M20 94h59m-59 14h44m-44 14h29" stroke="#8c69ce" strokeWidth="4" strokeLinecap="round" opacity=".8" />
      </g>
      <g transform="translate(282 113) rotate(12 42 43)" filter="url(#hero-shadow)">
        <rect width="86" height="79" rx="13" fill="url(#hero-cal)" stroke="#9e7be2" />
        <path d="M0 23h86M22 0v11M64 0v11" stroke="#b99bef" strokeWidth="2" strokeLinecap="round" />
        <g fill="#c5aef0">
          <circle cx="23" cy="38" r="3" />
          <circle cx="43" cy="38" r="3" />
          <circle cx="63" cy="38" r="3" />
          <circle cx="23" cy="57" r="3" />
          <circle cx="63" cy="57" r="3" />
        </g>
        <rect x="35" y="49" width="16" height="16" rx="4" fill="#dfceff" />
        <path d="m39 57 3 3 5-6" stroke="#5a369f" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
      </g>
      <path
        d="M321 47c1 9 4 12 13 13-9 1-12 4-13 13-1-9-4-12-13-13 9-1 12-4 13-13ZM143 164c.7 6 2.5 8 9 9-6.5.7-8.3 2.5-9 9-.8-6.5-2.5-8.3-9-9 6.5-1 8.2-3 9-9Z"
        fill="#dac3ff"
      />
      <circle cx="155" cy="72" r="2" fill="#cfb6ff" />
      <circle cx="371" cy="87" r="2.5" fill="#c6a8fa" />
      <circle cx="253" cy="223" r="2" fill="#c6a8fa" />
    </svg>
  );
}

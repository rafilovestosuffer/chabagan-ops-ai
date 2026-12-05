// The CHA-BAGAN OPS AI mark: "two leaves and a bud", the tea picker's rule, with the bud as a live status light.
// Drawn as inline SVG so it stays sharp at every size and needs no image file.

export function LogoMark({ className = "size-9", glow = true }: { className?: string; glow?: boolean }) {
  return (
    <svg viewBox="0 0 64 64" className={className} aria-hidden>
      <path d="M31 56C30 44 22 34 9 32C12 44 20 52 31 56Z" fill="#10b981" />
      <path d="M33 56C34 42 43 30 57 27C55 41 46 51 33 56Z" fill="#6ee7b7" />
      <path d="M32 56V30" stroke="#6ee7b7" strokeWidth="2.5" strokeLinecap="round" />
      {glow && <circle cx="32" cy="20" r="14" fill="none" stroke="#f4f4f5" strokeOpacity=".25" strokeWidth="2" />}
      <circle cx="32" cy="20" r="9" fill="#f4f4f5" />
    </svg>
  );
}

// Lijniconen van ACE Portaal (24x24, lijndikte 1.8). Voeg nieuwe iconen hier toe, niet in de schermen zelf.
const PATHS = {
  dashboard: 'M3 3h7v9H3zM14 3h7v5h-7zM14 12h7v9h-7zM3 16h7v5H3z',
  facturen: 'M6 2h9l5 5v15H6zM14 2v6h6M9 13h7M9 17h5',
  planning: 'M3 4h18v17H3zM3 9h18M8 2v4M16 2v4',
  leveringen: 'M1 6h13v10H1zM14 10h5l3 3v3h-8M4 18a2 2 0 1 0 4 0a2 2 0 1 0-4 0M16 18a2 2 0 1 0 4 0a2 2 0 1 0-4 0',
  archief: 'M2 3h20v5H2zM4 8v13h16V8M10 12h4',
  dossiers: 'M3 6a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z',
  regelgeving: 'M12 3v18M5 7h14M7 7l-3 7a3 3 0 0 0 6 0zM17 7l-3 7a3 3 0 0 0 6 0z',
  sjablonen: 'M4 3h16v18H4zM8 8h8M8 12h8M8 16h4',
  beheer: 'M9 12a3 3 0 1 0 6 0a3 3 0 1 0-6 0M12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M5 19l2-2M17 7l2-2',
  afmelden: 'M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10',
  zoeken: 'M4 11a7 7 0 1 0 14 0a7 7 0 1 0-14 0M21 21l-5-5',
} as const

export type IconName = keyof typeof PATHS

export default function Icon({ name, size = 18 }: { name: IconName; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={PATHS[name]} />
    </svg>
  )
}

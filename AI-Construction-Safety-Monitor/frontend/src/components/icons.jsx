// Small inline SVG icon set (stroke icons, 24x24 grid); no icon dependency.
const Svg = ({ children, size = 18, className = '', ...rest }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9"
    strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className={`icon ${className}`} {...rest}>
    {children}
  </svg>
);

export const HardHatIcon = (p) => (
  <Svg {...p}><path d="M3 18h18v2H3z" /><path d="M5 18a7 7 0 0 1 14 0" /><path d="M10 11V6.5h4V11" /></Svg>
);
export const VestIcon = (p) => (
  <Svg {...p}><path d="M8 3 5 6v15h5v-7h4v7h5V6l-3-3-2 5h-4z" /><path d="M5 15h5M14 15h5" /></Svg>
);
export const GaugeIcon = (p) => (
  <Svg {...p}><path d="M4 19a9 9 0 1 1 16 0" /><path d="m12 14 4-5" /><circle cx="12" cy="14" r="1.3" /></Svg>
);
export const ListIcon = (p) => (
  <Svg {...p}><path d="M9 6h11M9 12h11M9 18h11" /><circle cx="4.5" cy="6" r="1" /><circle cx="4.5" cy="12" r="1" /><circle cx="4.5" cy="18" r="1" /></Svg>
);
export const CheckIcon = (p) => <Svg {...p}><path d="m5 12.5 4.5 4.5L19 7.5" /></Svg>;
export const XIcon = (p) => <Svg {...p}><path d="M6 6l12 12M18 6 6 18" /></Svg>;
export const AlertIcon = (p) => (
  <Svg {...p}><path d="M12 3 2 20h20z" /><path d="M12 10v4.5" /><circle cx="12" cy="17.2" r=".6" fill="currentColor" /></Svg>
);
export const ClockIcon = (p) => <Svg {...p}><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></Svg>;
export const RefreshIcon = (p) => (
  <Svg {...p}><path d="M20 11a8 8 0 0 0-14.6-4.5L4 8" /><path d="M4 3.5V8h4.5" /><path d="M4 13a8 8 0 0 0 14.6 4.5L20 16" /><path d="M20 20.5V16h-4.5" /></Svg>
);
export const ImageIcon = (p) => (
  <Svg {...p}><rect x="3" y="4" width="18" height="16" rx="2" /><circle cx="9" cy="10" r="1.8" /><path d="m21 16-5-5-9 9" /></Svg>
);
export const VideoIcon = (p) => (
  <Svg {...p}><rect x="3" y="6" width="13" height="12" rx="2" /><path d="m16 10 5-3v10l-5-3" /></Svg>
);
export const SearchIcon = (p) => <Svg {...p}><circle cx="11" cy="11" r="6.5" /><path d="m20 20-4.2-4.2" /></Svg>;
export const ChevronLeftIcon = (p) => <Svg {...p}><path d="m15 5-7 7 7 7" /></Svg>;
export const ChevronRightIcon = (p) => <Svg {...p}><path d="m9 5 7 7-7 7" /></Svg>;
export const ShieldIcon = (p) => (
  <Svg {...p}><path d="M12 3 4.5 6v5.5c0 4.6 3.2 8.4 7.5 9.5 4.3-1.1 7.5-4.9 7.5-9.5V6z" /><path d="m9 12 2.2 2.2L15.5 10" /></Svg>
);
export const FilterIcon = (p) => <Svg {...p}><path d="M4 5h16l-6 7.5V19l-4 1.5v-8z" /></Svg>;
export const UploadIcon = (p) => (
  <Svg {...p}><path d="M12 15V4" /><path d="m7 9 5-5 5 5" /><path d="M4 15v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4" /></Svg>
);
export const ExternalIcon = (p) => (
  <Svg {...p}><path d="M14 4h6v6" /><path d="M20 4 11 13" /><path d="M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5" /></Svg>
);

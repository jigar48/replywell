export const Logo = ({ size = 24 }: { size?: number }) => (
  <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
    <rect width="32" height="32" rx="7" fill="#123f3d" />
    <path d="M9 6h14a4 4 0 0 1 4 4v8a4 4 0 0 1-4 4h-8l-6 5v-5a4 4 0 0 1-4-4v-8a4 4 0 0 1 4-4z" fill="#fff" />
    <path d="M11 14.200l3.600 3.600 6.800-7" fill="none" stroke="#ff7a59" strokeWidth="3.200" strokeLinecap="round" strokeLinejoin="round" />
  </svg>
);

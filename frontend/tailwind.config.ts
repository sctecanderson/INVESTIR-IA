import type { Config } from 'tailwindcss';

export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        bg: '#0B1020',
        surface: '#111A2D',
        elevated: '#151F32',
        line: '#1F2B42',
        primary: '#38BDF8',
        success: '#16A34A',
        danger: '#DC4545',
        ai: '#A78BFA',
        warn: '#D97706',
        ink: '#E2E8F0',
        muted: '#64748B',
        subtle: '#94A3B8',
      },
      fontFamily: {
        sans: ['Inter', 'system-ui', 'sans-serif'],
        mono: ['"JetBrains Mono"', 'ui-monospace', 'monospace'],
      },
    },
  },
  plugins: [],
} satisfies Config;

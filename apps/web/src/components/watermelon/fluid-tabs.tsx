// Adapted from Watermelon UI "fluid-tabs" (ui.watermelon.sh).
// Changes for NagarSuno: controlled value, ARIA tablist semantics, count
// badges, scrollable on narrow phones, Dusk palette, no react-icons demo data.
import { motion } from 'motion/react';
import { useId, type FC, type ReactNode } from 'react';
import { cn } from '@/lib/utils';

export interface TabItem {
  id: string;
  label: string;
  icon?: ReactNode;
  count?: number;
}

interface FluidTabsProps {
  tabs: TabItem[];
  value: string;
  onChange: (id: string) => void;
  label: string;
  className?: string;
}

export const FluidTabs: FC<FluidTabsProps> = ({ tabs, value, onChange, label, className }) => {
  const group = useId();
  return (
    <div role="tablist" aria-label={label} className={cn('relative flex w-full min-w-0 max-w-full items-center gap-1 overflow-x-auto sm:w-auto rounded-full border border-line bg-secondary p-1 [scrollbar-width:none]', className)}>
      {tabs.map((tab) => {
        const isActive = value === tab.id;
        return (
          <button
            key={tab.id}
            type="button"
            role="tab"
            aria-selected={isActive}
            onClick={() => onChange(tab.id)}
            className="group relative min-h-11 shrink-0 rounded-full px-4 outline-none focus-visible:ring-2 focus-visible:ring-ember/60"
          >
            {isActive && (
              <motion.div
                layoutId={`${group}-active-pill`}
                transition={{ type: 'spring', stiffness: 280, damping: 25, mass: 0.8 }}
                className="absolute inset-0 rounded-full border border-white bg-surface shadow-civic-sm"
              />
            )}
            <span className={cn('relative z-10 flex items-center gap-2 whitespace-nowrap text-[0.95rem] transition-colors', isActive ? 'font-semibold text-plum' : 'font-semibold text-muted group-hover:text-ink')}>
              {tab.icon ? <motion.span animate={{ scale: isActive ? 1.06 : 1 }} transition={{ type: 'spring', stiffness: 300, damping: 15 }} className="flex shrink-0">{tab.icon}</motion.span> : null}
              {tab.label}
              {typeof tab.count === 'number' ? (
                <span className={cn('tabular grid min-w-6 place-items-center rounded-full px-1.5 text-xs', isActive ? 'bg-plum text-white' : 'bg-mist-deep text-muted')}>{tab.count}</span>
              ) : null}
            </span>
          </button>
        );
      })}
    </div>
  );
};

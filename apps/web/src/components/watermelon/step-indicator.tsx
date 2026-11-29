// Adapted from Watermelon UI "step-indicator" (ui.watermelon.sh).
// Changes for NagarSuno: controlled `current` step, completed/current states,
// an always-visible label for the current step (touch screens have no hover),
// Dusk palette tokens, and no demo padding.
import { cn } from '@/lib/utils';
import { AnimatePresence, motion } from 'motion/react';
import type { ComponentType } from 'react';

export type Step = {
  id: string;
  label: string;
  icon: ComponentType<{ className?: string }>;
};

interface StepIndicatorProps {
  steps: Step[];
  current: number;
  className?: string;
  label?: string;
}

export const StepIndicator = ({ steps, current, className, label }: StepIndicatorProps) => {
  const index = Math.min(Math.max(current, 0), steps.length - 1);
  const active = steps[index];
  return (
    <div className={cn('grid w-full gap-3', className)}>
      <ol className="flex w-full items-center gap-2" aria-label={label}>
        {steps.map((step, position) => {
          const done = position < index;
          const now = position === index;
          return (
            <li key={step.id} className="flex-1" aria-current={now ? 'step' : undefined}><span className="sr-only">{`${position + 1}. ${step.label}`}</span>
              <div className="relative h-2.5 overflow-hidden rounded-full bg-mist-deep" aria-hidden="true">
                <motion.div
                  className={cn('absolute inset-y-0 left-0 rounded-full', now ? 'bg-plum' : 'bg-ember')}
                  initial={false}
                  animate={{ width: done || now ? '100%' : '0%' }}
                  transition={{ type: 'spring', bounce: 0, duration: 0.5 }}
                />
              </div>
            </li>
          );
        })}
      </ol>
      <div className="flex min-h-10 items-center justify-between gap-3" aria-hidden="true">
        <AnimatePresence mode="popLayout" initial={false}>
          {active ? (
            <motion.div
              key={active.id}
              initial={{ opacity: 0, y: 6, filter: 'blur(4px)' }}
              animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
              exit={{ opacity: 0, y: -6, filter: 'blur(4px)' }}
              transition={{ type: 'spring', bounce: 0, duration: 0.4 }}
              className="inline-flex items-center gap-2 rounded-full bg-plum px-4 py-2 text-white"
            >
              <active.icon className="size-5" />
              <span className="text-base font-semibold">{active.label}</span>
            </motion.div>
          ) : null}
        </AnimatePresence>
        <span className="text-sm font-semibold text-muted">{`${index + 1} / ${steps.length}`}</span>
      </div>
    </div>
  );
};

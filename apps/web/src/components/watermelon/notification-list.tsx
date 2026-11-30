// Adapted from Watermelon UI "notification-list" (ui.watermelon.sh).
// Changes for NagarSuno: real notification data instead of demo items, a
// labelled expand button instead of hover, links into complaints, ARIA
// list semantics and Dusk palette. Keeps the spring "stacked cards" motion.
import { ArrowUpRight, BellRing, ChevronDown } from 'lucide-react';
import { motion, type Transition } from 'motion/react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { cn } from '@/lib/utils';

export type StackItem = { id: string; title: string; subtitle?: string; time: string; to?: string; unread?: boolean };

const transition: Transition = { type: 'spring', stiffness: 300, damping: 26 };

export function NotificationStack({ items, expandLabel, collapseLabel, emptyLabel }: { items: StackItem[]; expandLabel: string; collapseLabel: string; emptyLabel: string }) {
  const [open, setOpen] = useState(false);
  if (items.length === 0) return <p className="rounded-civic-lg border border-dashed border-line bg-surface/60 px-4 py-5 text-muted">{emptyLabel}</p>;
  const shown = items.slice(0, 4);
  return (
    <div className="grid gap-2">
      <motion.ul className="relative grid" initial={false} animate={open ? 'expanded' : 'collapsed'}>
        {shown.map((item, index) => (
          <motion.li
            key={item.id}
            variants={{
              collapsed: { marginTop: index === 0 ? 0 : -58, scaleX: 1 - index * 0.04, opacity: index > 2 ? 0 : 1 },
              expanded: { marginTop: index === 0 ? 0 : 8, scaleX: 1, opacity: 1 },
            }}
            transition={transition}
            style={{ zIndex: shown.length - index }}
            className="relative origin-top"
            aria-hidden={!open && index > 0 ? true : undefined}
          >
            <div className="flex min-h-[4.25rem] items-center gap-3 rounded-civic-lg border border-line bg-surface px-4 py-3 shadow-civic-sm">
              <span className={cn('grid size-10 shrink-0 place-items-center rounded-full', item.unread ? 'bg-peach text-ember' : 'bg-secondary text-muted')} aria-hidden="true">
                <BellRing className="size-5" />
              </span>
              <div className="min-w-0 flex-1">
                <p className={cn('line-clamp-2 leading-snug', item.unread ? 'font-semibold text-ink' : 'text-ink')}>{item.title}</p>
                <p className="text-sm text-muted">{[item.subtitle, item.time].filter(Boolean).join(' · ')}</p>
              </div>
              {item.to && (open || index === 0) ? (
                <Link to={item.to} className="grid size-10 shrink-0 place-items-center rounded-full bg-secondary text-ink hover:bg-peach" aria-label={item.title}>
                  <ArrowUpRight className="size-5" aria-hidden="true" />
                </Link>
              ) : null}
            </div>
          </motion.li>
        ))}
      </motion.ul>
      {shown.length > 1 ? (
        <button type="button" onClick={() => setOpen((value) => !value)} aria-expanded={open} className="inline-flex min-h-10 w-fit items-center gap-1.5 rounded-full px-3 text-sm font-semibold text-muted hover:bg-secondary hover:text-ink">
          <motion.span animate={{ rotate: open ? 180 : 0 }} transition={transition}><ChevronDown className="size-4" aria-hidden="true" /></motion.span>
          {open ? collapseLabel : expandLabel}
        </button>
      ) : null}
    </div>
  );
}

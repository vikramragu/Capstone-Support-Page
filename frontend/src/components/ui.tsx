/** Small components with the Stitch design's classes (design/*.html). All text is rendered
 * by React, which escapes it, so review and question text can never run as HTML (IN-08, AC-06). */
import { AnimatePresence, motion } from "motion/react";
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";

export function cx(...parts: (string | false | null | undefined)[]) {
  return parts.filter(Boolean).join(" ");
}

export function Icon({ name, className }: { name: string; className?: string }) {
  return (
    <span className={cx("material-symbols-outlined", className)} aria-hidden="true">
      {name}
    </span>
  );
}

export function Card({ children, className, as = "section" }: { children: ReactNode; className?: string; as?: "section" | "article" | "div" }) {
  const Tag = as;
  return (
    <Tag className={cx("bg-surface-container-lowest border border-outline-variant rounded-md shadow-sm", className)}>
      {children}
    </Tag>
  );
}

export type Tone = "success" | "warning" | "error" | "neutral" | "primary";
const TONES: Record<Tone, string> = {
  success: "bg-success-container text-on-success-container",
  warning: "bg-warning-container text-on-warning-container",
  error: "bg-error-container text-on-error-container",
  neutral: "bg-surface-container-low text-on-neutral-container",
  primary: "bg-primary-container text-on-primary-container",
};

export function Badge({ tone = "neutral", icon, children, className }: { tone?: Tone; icon?: string; children: ReactNode; className?: string }) {
  return (
    <span
      className={cx(
        "inline-flex items-center gap-gutter-xs px-gutter-sm py-0.5 rounded-full font-label text-label-sm whitespace-nowrap",
        TONES[tone],
        className,
      )}
    >
      {icon && <Icon name={icon} className="text-label-md" />}
      <span>{children}</span>
    </span>
  );
}

export function CountPill({ children }: { children: ReactNode }) {
  return (
    <span className="px-gutter-sm py-0.5 rounded-full bg-surface-container-low font-label text-label-sm tabular-nums shrink-0">
      {children}
    </span>
  );
}

type ButtonProps = React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "danger" | "ghost";
  icon?: string;
  busy?: boolean;
};
export function Button({ variant = "secondary", icon, busy, children, className, disabled, ...rest }: ButtonProps) {
  const styles = {
    primary: "bg-primary text-on-primary hover:opacity-90",
    secondary: "bg-surface-container-lowest text-on-surface border border-outline-variant hover:bg-surface-container-low",
    danger: "bg-surface-container-lowest text-error border border-outline-variant hover:bg-error-container",
    ghost: "text-on-surface-variant hover:text-on-surface hover:bg-surface-container-low",
  }[variant];
  return (
    <button
      type="button"
      disabled={disabled || busy}
      className={cx(
        "inline-flex items-center justify-center gap-gutter-xs px-gutter-md py-gutter-sm rounded font-label text-label-lg",
        "transition-colors duration-state-change ease-state-change focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary",
        "disabled:opacity-50 disabled:cursor-not-allowed",
        styles,
        className,
      )}
      {...rest}
    >
      {busy ? <Icon name="progress_activity" className="text-title-md animate-spin" /> : icon && <Icon name={icon} className="text-title-md" />}
      {children}
    </button>
  );
}

export function SourceChip({ url, title }: { url: string; title: string }) {
  return (
    <a
      href={url}
      target="_blank"
      rel="noopener noreferrer"
      className="inline-flex max-w-full items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-surface-container-low border border-outline-variant text-on-surface hover:bg-surface-container font-label text-label-sm"
    >
      <span className="break-words min-w-0">{title}</span>
      <Icon name="open_in_new" className="text-label-md text-on-surface-variant shrink-0" />
    </a>
  );
}

export function EmptyState({ icon, title, hint, action }: { icon: string; title: string; hint?: string; action?: ReactNode }) {
  return (
    <Card className="p-gutter-xl flex flex-col items-center text-center gap-gutter-sm">
      <Icon name={icon} className="text-headline-lg text-on-surface-variant" />
      <h2 className="font-title text-title-md text-on-surface">{title}</h2>
      {hint && <p className="font-body text-body-sm text-on-surface-variant max-w-md">{hint}</p>}
      {action}
    </Card>
  );
}

export function Skeleton({ rows = 3, className }: { rows?: number; className?: string }) {
  return (
    <Card className={cx("p-gutter-lg flex flex-col gap-gutter-sm", className)}>
      <div className="h-5 w-1/3 rounded bg-surface-container-low animate-pulse" />
      {Array.from({ length: rows }).map((_, i) => (
        <div key={i} className="h-4 rounded bg-surface-container-low animate-pulse" style={{ width: `${90 - i * 12}%` }} />
      ))}
    </Card>
  );
}

export function Banner({ tone = "warning", icon = "info", children, action }: { tone?: Tone; icon?: string; children: ReactNode; action?: ReactNode }) {
  return (
    <div className={cx("border border-outline-variant rounded-md px-gutter-md py-gutter-sm flex flex-wrap items-center justify-between gap-gutter-sm", TONES[tone])}>
      <div className="flex items-center gap-gutter-sm">
        <Icon name={icon} className="text-title-md shrink-0" />
        <span className="font-label text-label-md">{children}</span>
      </div>
      {action}
    </div>
  );
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const msg = error instanceof Error ? error.message : "Something went wrong.";
  return (
    <Banner tone="error" icon="cloud_off" action={onRetry && <Button icon="refresh" onClick={onRetry}>Retry</Button>}>
      {msg}
    </Banner>
  );
}

// --- overlays ---------------------------------------------------------------------------

export function Dialog({ open, title, children, onClose, footer }: { open: boolean; title: string; children: ReactNode; onClose: () => void; footer?: ReactNode }) {
  useEscape(open, onClose);
  return (
    <AnimatePresence>
      {open && (
        <motion.div
          className="fixed inset-0 z-50 bg-on-surface/40 flex items-center justify-center p-gutter-md"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          onClick={onClose}
        >
          <motion.div
            role="dialog"
            aria-modal="true"
            aria-label={title}
            className="w-full max-w-md bg-surface-container-lowest border border-outline-variant rounded-md shadow-lg p-gutter-lg flex flex-col gap-gutter-md"
            initial={{ y: 8, opacity: 0 }}
            animate={{ y: 0, opacity: 1 }}
            exit={{ y: 8, opacity: 0 }}
            transition={{ duration: 0.2, ease: [0.2, 0, 0, 1] }}
            onClick={(e) => e.stopPropagation()}
          >
            <h2 className="font-title text-title-md text-on-surface">{title}</h2>
            <div className="font-body text-body-md text-on-surface-variant">{children}</div>
            {footer && <div className="flex justify-end gap-gutter-sm">{footer}</div>}
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

export function Drawer({ open, title, children, onClose }: { open: boolean; title: string; children: ReactNode; onClose: () => void }) {
  useEscape(open, onClose);
  return (
    <AnimatePresence>
      {open && (
        <motion.div className="fixed inset-0 z-40 bg-on-surface/40 flex justify-end" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={onClose}>
          <motion.aside
            role="dialog"
            aria-modal="true"
            aria-label={title}
            className="w-full max-w-lg h-full bg-surface-container-lowest border-l border-outline-variant p-gutter-lg shadow-lg flex flex-col gap-gutter-md overflow-y-auto"
            initial={{ x: 40, opacity: 0 }}
            animate={{ x: 0, opacity: 1 }}
            exit={{ x: 40, opacity: 0 }}
            transition={{ duration: 0.2, ease: [0.2, 0, 0, 1] }}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between gap-gutter-sm border-b border-outline-variant pb-gutter-sm">
              <h2 className="font-title text-title-md text-on-surface">{title}</h2>
              <button type="button" aria-label="Close" onClick={onClose} className="w-8 h-8 rounded border border-outline-variant flex items-center justify-center text-on-surface-variant hover:bg-surface-container-low">
                <Icon name="close" className="text-title-md" />
              </button>
            </div>
            {children}
          </motion.aside>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

function useEscape(open: boolean, onClose: () => void) {
  useEffect(() => {
    if (!open) return;
    const fn = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", fn);
    return () => window.removeEventListener("keydown", fn);
  }, [open, onClose]);
}

// --- toasts -----------------------------------------------------------------------------

type Toast = { id: number; text: string; tone: Tone; icon: string };
const ToastContext = createContext<(text: string, tone?: Tone, icon?: string) => void>(() => {});
export const useToast = () => useContext(ToastContext);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const push = useCallback((text: string, tone: Tone = "success", icon = tone === "error" ? "error" : "check_circle") => {
    const id = Date.now() + Math.random();
    setToasts((t) => [...t, { id, text, tone, icon }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 5000);
  }, []);
  return (
    <ToastContext.Provider value={push}>
      {children}
      <div className="fixed bottom-4 right-4 z-50 flex flex-col gap-gutter-sm" aria-live="polite">
        <AnimatePresence>
          {toasts.map((t) => (
            <motion.div
              key={t.id}
              initial={{ y: 8, opacity: 0 }}
              animate={{ y: 0, opacity: 1 }}
              exit={{ opacity: 0 }}
              className="bg-surface-container-lowest border border-outline-variant rounded-md px-gutter-md py-gutter-sm shadow-lg flex items-center gap-gutter-sm max-w-sm"
            >
              <Icon name={t.icon} className={cx("text-title-md", t.tone === "error" ? "text-error" : t.tone === "warning" ? "text-warning" : "text-success")} />
              <span className="font-body text-body-sm text-on-surface">{t.text}</span>
              <button type="button" aria-label="Dismiss" className="text-on-surface-variant hover:text-on-surface" onClick={() => setToasts((x) => x.filter((y) => y.id !== t.id))}>
                <Icon name="close" className="text-label-lg" />
              </button>
            </motion.div>
          ))}
        </AnimatePresence>
      </div>
    </ToastContext.Provider>
  );
}

export function Tabs<T extends string>({ value, options, onChange, label }: { value: T; options: { value: T; label: string; count?: number }[]; onChange: (v: T) => void; label: string }) {
  return (
    <div role="tablist" aria-label={label} className="inline-flex flex-wrap items-center gap-gutter-xs p-gutter-xs rounded bg-surface-container-low border border-outline-variant self-start">
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          role="tab"
          aria-selected={value === o.value}
          onClick={() => onChange(o.value)}
          className={cx(
            "px-gutter-md py-gutter-xs rounded-sm font-label text-label-md inline-flex items-center gap-gutter-xs",
            value === o.value ? "bg-surface-container-lowest text-on-surface shadow-sm" : "text-on-surface-variant hover:text-on-surface",
          )}
        >
          {o.label}
          {o.count !== undefined && <span className="tabular-nums text-on-surface-variant">{o.count}</span>}
        </button>
      ))}
    </div>
  );
}

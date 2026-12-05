import type { ReactNode } from "react";
import { motion, type HTMLMotionProps } from "motion/react";

type Props = Omit<HTMLMotionProps<"button">, "children"> & {
  /** Fills the button with the accent (armed / selected / enabled START). */
  lit: boolean;
  /** Sets aria-pressed for toggle buttons; leave undefined for plain buttons. */
  pressed?: boolean;
  children: ReactNode;
};

// Shared button for chips, pads, segmented buttons and START. The accent fill is a separate layer that
// fades with opacity (the only thing animated besides the press transform), and the label flips colour with it.
export function LitButton({ lit, pressed, className = "", children, disabled, ...rest }: Props) {
  return (
    <motion.button
      type="button"
      aria-pressed={pressed}
      disabled={disabled}
      whileTap={disabled ? undefined : { scale: 0.97, y: 1 }}
      transition={{ duration: 0.12 }}
      className={`relative overflow-hidden ${className}`}
      {...rest}
    >
      <motion.span
        aria-hidden
        className="pointer-events-none absolute inset-0 bg-accent"
        initial={false}
        animate={{ opacity: lit ? 1 : 0 }}
        transition={{ duration: 0.14 }}
      />
      <span className={`relative transition-colors duration-150 ${lit ? "text-accent-ink" : "text-inherit"}`}>{children}</span>
    </motion.button>
  );
}

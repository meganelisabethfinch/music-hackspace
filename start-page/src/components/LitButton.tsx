import type { ReactNode } from "react";
import { motion, type HTMLMotionProps } from "motion/react";

type Props = Omit<HTMLMotionProps<"button">, "children"> & {
  /** Lights the button with the accent (armed / selected / enabled START). */
  lit: boolean;
  /** "fill" floods the button orange and flips the label dark; "ring" draws an orange border and leaves the label alone. */
  litStyle?: "fill" | "ring";
  /** Rendered underneath everything else (e.g. a photo with its dimming layers). */
  backdrop?: ReactNode;
  /** Sets aria-pressed for toggle buttons; leave undefined for plain buttons. */
  pressed?: boolean;
  children: ReactNode;
};

// Shared button for chips, pads, segmented buttons and START. The accent layer is separate and fades with opacity
// (the only thing animated besides the press transform).
export function LitButton({ lit, litStyle = "fill", backdrop, pressed, className = "", children, disabled, ...rest }: Props) {
  const fill = litStyle === "fill";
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
      {backdrop}
      <motion.span
        aria-hidden
        className={`pointer-events-none absolute inset-0 ${fill ? "bg-accent" : "rounded-panel border-2 border-accent"}`}
        initial={false}
        animate={{ opacity: lit ? 1 : 0 }}
        transition={{ duration: 0.14 }}
      />
      <span className={`relative transition-colors duration-150 ${fill && lit ? "text-accent-ink" : "text-inherit"}`}>{children}</span>
    </motion.button>
  );
}

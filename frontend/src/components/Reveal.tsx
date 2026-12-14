import { motion } from 'motion/react'
import type { ReactNode } from 'react'

/**
 * Scroll reveal: content rises and fades in the first time it enters the
 * viewport. Deliberately restrained — a short 14px rise over 0.55s with
 * the app's standard ease — so pages feel composed rather than animated
 * for their own sake. Honors reduced motion via the app-wide MotionConfig
 * (reducedMotion="user"), which collapses these transforms automatically.
 */
export function Reveal({
  children,
  delay = 0,
  className,
}: {
  children: ReactNode
  delay?: number
  className?: string
}) {
  return (
    <motion.div
      className={className}
      initial={{ opacity: 0, y: 14 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, margin: '-40px' }}
      transition={{ duration: 0.55, delay, ease: [0.2, 0.8, 0.2, 1] }}
    >
      {children}
    </motion.div>
  )
}

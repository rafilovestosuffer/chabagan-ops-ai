import * as React from "react"
import { cva, type VariantProps } from "class-variance-authority"
import { cn } from "cn"
import { Slot } from "radix-ui"

const buttonVariants = cva(
  "group/button inline-flex shrink-0 items-center justify-center rounded-lg border border-transparent bg-clip-padding text-sm font-medium whitespace-nowrap transition-all duration-200 ease-out outline-none hover:-translate-y-px select-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 active:not-aria-[haspopup]:translate-y-px disabled:pointer-events-none disabled:opacity-50 aria-invalid:border-destructive aria-invalid:ring-3 aria-invalid:ring-destructive/20 dark:aria-invalid:border-destructive/50 dark:aria-invalid:ring-destructive/40 [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-4",
  {
    variants: {
      variant: {
        // 09c theme: white primary with a thin bottom edge and a small soft drop.
        default:
          "border-white bg-linear-to-b from-white to-[#f1f2f4] font-semibold text-primary-foreground shadow-[inset_0_-1px_0_#d4d4d8,0_2px_6px_rgb(0_0_0/0.25)] hover:to-white hover:shadow-[inset_0_-1px_0_#d4d4d8,0_0_0_4px_rgb(255_255_255/0.08),0_8px_22px_-6px_rgb(255_255_255/0.35)]",
        // Graphite surface with a faint top sheen.
        outline:
          "border-input bg-secondary bg-[linear-gradient(180deg,rgb(255_255_255/0.06),transparent_60%)] text-foreground shadow-[inset_0_1px_0_rgb(255_255_255/0.08)] hover:border-brand/50 hover:bg-accent hover:shadow-[inset_0_1px_0_rgb(255_255_255/0.08),0_0_16px_rgb(16_185_129/0.18)] aria-expanded:bg-accent",
        secondary:
          "border-input bg-secondary text-secondary-foreground shadow-[inset_0_1px_0_rgb(255_255_255/0.06)] hover:bg-accent aria-expanded:bg-accent",
        ghost:
          "hover:bg-accent hover:text-foreground aria-expanded:bg-accent aria-expanded:text-foreground",
        // Hazard stripes and a faint red glow, so a dangerous action never looks routine.
        destructive:
          "border-red-500/50 bg-[#1a0b0b] bg-[repeating-linear-gradient(-45deg,rgb(239_68_68/0.12)_0px,rgb(239_68_68/0.12)_6px,rgb(239_68_68/0.04)_6px,rgb(239_68_68/0.04)_12px)] font-semibold text-[#fecaca] shadow-[0_0_16px_rgb(239_68_68/0.2)] hover:border-red-400/70 hover:bg-[#2a0f0f] hover:shadow-[0_0_24px_rgb(239_68_68/0.4)] focus-visible:border-red-400 focus-visible:ring-red-500/30",
        link: "text-primary underline-offset-4 hover:underline",
      },
      size: {
        default:
          "h-8 gap-1.5 px-2.5 has-data-[icon=inline-end]:pr-2 has-data-[icon=inline-start]:pl-2",
        xs: "h-6 gap-1 rounded-[min(var(--radius-md),10px)] px-2 text-xs in-data-[slot=button-group]:rounded-lg has-data-[icon=inline-end]:pr-1.5 has-data-[icon=inline-start]:pl-1.5 [&_svg:not([class*='size-'])]:size-3",
        sm: "h-7 gap-1 rounded-[min(var(--radius-md),12px)] px-2.5 text-[0.875rem] in-data-[slot=button-group]:rounded-lg has-data-[icon=inline-end]:pr-1.5 has-data-[icon=inline-start]:pl-1.5 [&_svg:not([class*='size-'])]:size-3.5",
        lg: "h-9 gap-1.5 px-2.5 has-data-[icon=inline-end]:pr-2 has-data-[icon=inline-start]:pl-2",
        icon: "size-8",
        "icon-xs":
          "size-6 rounded-[min(var(--radius-md),10px)] in-data-[slot=button-group]:rounded-lg [&_svg:not([class*='size-'])]:size-3",
        "icon-sm":
          "size-7 rounded-[min(var(--radius-md),12px)] in-data-[slot=button-group]:rounded-lg",
        "icon-lg": "size-9",
      },
    },
    defaultVariants: {
      variant: "default",
      size: "default",
    },
  }
)

function Button({
  className,
  variant = "default",
  size = "default",
  asChild = false,
  ...props
}: React.ComponentProps<"button"> &
  VariantProps<typeof buttonVariants> & {
    asChild?: boolean
  }) {
  const Comp = asChild ? Slot.Root : "button"

  return (
    <Comp
      data-slot="button"
      data-variant={variant}
      data-size={size}
      className={cn(buttonVariants({ variant, size, className }))}
      {...props}
    />
  )
}

export { Button, buttonVariants }

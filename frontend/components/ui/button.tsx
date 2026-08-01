import { ButtonHTMLAttributes, forwardRef } from "react";

import { cn } from "@/lib/utils";

export const Button = forwardRef<HTMLButtonElement, ButtonHTMLAttributes<HTMLButtonElement>>(
  ({ className, ...props }, ref) => <button ref={ref} className={cn(className)} {...props} />,
);
Button.displayName = "Button";

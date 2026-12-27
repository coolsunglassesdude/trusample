import Image from "next/image";
import logo from "@/assets/trusample-logo.png";
import mark from "@/assets/trusample-mark.png";
import { cn } from "@/utils/cn";

interface LogoProps {
  /** The symbol without the name, for narrow places. */
  symbolOnly?: boolean;
  /** Set a height only. The width follows, so the logo keeps its proportions. */
  className?: string;
}

export function Logo({ symbolOnly = false, className }: LogoProps) {
  const image = symbolOnly ? mark : logo;
  // The largest height used. Next.js adds a version twice as large for dense screens.
  const height = 48;
  return (
    <Image
      src={image}
      alt="TruSample"
      height={height}
      width={Math.round((height * image.width) / image.height)}
      loading="eager"
      className={cn("w-auto", className)}
    />
  );
}

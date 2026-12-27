import { forwardRef, useEffect, useState, type ReactNode, type AnchorHTMLAttributes } from "react";
import { Link as RouterLink } from "@tanstack/react-router";
import { Theme } from "@astryxdesign/core/theme";
import { LinkProvider } from "@astryxdesign/core/Link";
import { mkchainTheme } from "@/themes/mkchain/mkchain";

type Mode = "light" | "dark";

function readMode(): Mode {
  if (typeof document === "undefined") return "light";
  return document.documentElement.classList.contains("dark") ? "dark" : "light";
}

/**
 * Follows the `.dark` class that ThemeToggle and the inline init script put on
 * <html>, so Astryx components and the app's own Tailwind colors switch together.
 */
function useHtmlDarkClass(): Mode {
  const [mode, setMode] = useState<Mode>("light");
  useEffect(() => {
    setMode(readMode());
    const observer = new MutationObserver(() => setMode(readMode()));
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
    return () => observer.disconnect();
  }, []);
  return mode;
}

type AnchorProps = AnchorHTMLAttributes<HTMLAnchorElement> & { to?: string };

/** Internal paths go through the TanStack router; anything else stays a plain anchor. */
const RouterAnchor = forwardRef<HTMLAnchorElement, AnchorProps>(function RouterAnchor(
  { href, to, ...rest },
  ref,
) {
  const target = to ?? href ?? "";
  if (target.startsWith("/") && !target.startsWith("//") && !/[?#]/.test(target)) {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    return <RouterLink ref={ref} to={target as any} {...(rest as Record<string, unknown>)} />;
  }
  return <a ref={ref} href={href} {...rest} />;
});

export function AppTheme({ children }: { children: ReactNode }) {
  const mode = useHtmlDarkClass();
  return (
    <Theme theme={mkchainTheme} mode={mode}>
      <LinkProvider component={RouterAnchor}>{children}</LinkProvider>
    </Theme>
  );
}

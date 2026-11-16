import { MenuIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
} from "@/components/ui/sheet";

type Link = { label: string; href: string; current?: boolean };

type Props = {
  links: Link[];
  email: string | null;
  logoutUrl: string;
  csrfToken: string;
};

/* Mobile navigation in a shadcn/ui Sheet. Links are ordinary anchors and log out is the same
   CSRF-protected POST form as the desktop header. */
export function MobileNav({ links, email, logoutUrl, csrfToken }: Props) {
  return (
    <Sheet>
      <SheetTrigger asChild>
        <Button variant="outline" className="border-ink text-ink hover:bg-paper-deep" aria-label="Open menu">
          <MenuIcon aria-hidden="true" />
          Menu
        </Button>
      </SheetTrigger>
      <SheetContent side="right" className="w-[85vw] max-w-sm" aria-describedby={undefined}>
        <SheetHeader className="border-b border-rule">
          <SheetTitle className="font-serif text-xl font-normal">CARE Cruise</SheetTitle>
          {email ? (
            <SheetDescription>Signed in as {email}</SheetDescription>
          ) : (
            <SheetDescription>Browse sailings, then sign in to book.</SheetDescription>
          )}
        </SheetHeader>
        <nav aria-label="Site" className="px-4">
          <ul className="m-0 list-none p-0">
            {links.map((l) => (
              <li key={l.href} className="border-b border-rule">
                <a
                  href={l.href}
                  aria-current={l.current ? "page" : undefined}
                  className={"block py-3 text-[17px] no-underline" + (l.current ? " font-semibold" : "")}
                >
                  {l.label}
                </a>
              </li>
            ))}
          </ul>
        </nav>
        {email && (
          <form method="post" action={logoutUrl} className="px-4">
            <input type="hidden" name="csrfmiddlewaretoken" value={csrfToken} />
            <Button type="submit" variant="outline" className="w-full border-ink">
              Log out
            </Button>
          </form>
        )}
      </SheetContent>
    </Sheet>
  );
}

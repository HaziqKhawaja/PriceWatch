import { toast } from "sonner";
import { LogOut, Mail, User as UserIcon } from "lucide-react";
import { useMe, useSendVerificationEmail } from "@/api/queries/auth";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { useLogoutAction } from "./useLogoutAction";

export function UserMenu() {
  const { data: user } = useMe();
  const logout = useLogoutAction();
  const sendVerification = useSendVerificationEmail();
  const unverified = user?.email_alerts_available === true && !user.email_verified;
  const sendVerificationEmail = () =>
    sendVerification.mutate(undefined, {
      onSuccess: () => toast.success(`Verification email sent to ${user?.email ?? ""}`),
      onError: (error) => toast.error(error.message),
    });
  const initial = user?.email.charAt(0).toUpperCase();
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          variant="ghost"
          size="icon"
          className="rounded-full"
          aria-label="Account menu"
        >
          {initial ? (
            <span className="flex h-7 w-7 items-center justify-center rounded-full bg-secondary text-xs font-semibold">
              {initial}
            </span>
          ) : (
            <UserIcon aria-hidden="true" />
          )}
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-56">
        {user && (
          <>
            <DropdownMenuLabel className="truncate font-normal text-muted-foreground">
              {user.email}
            </DropdownMenuLabel>
            {unverified && (
              <DropdownMenuLabel className="pt-0 text-xs font-normal text-price-up">
                Email not verified
              </DropdownMenuLabel>
            )}
            <DropdownMenuSeparator />
          </>
        )}
        {unverified && (
          <DropdownMenuItem
            disabled={sendVerification.isPending}
            onSelect={sendVerificationEmail}
          >
            <Mail className="mr-2 h-4 w-4" aria-hidden="true" />
            Send verification email
          </DropdownMenuItem>
        )}
        <DropdownMenuItem onSelect={logout}>
          <LogOut className="mr-2 h-4 w-4" aria-hidden="true" />
          Log out
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

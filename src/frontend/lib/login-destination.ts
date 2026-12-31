const HOME: Record<string, string> = {
  employee: "/me",
  hr: "/hr",
  approver: "/approver/credentials",
};

type LoginDestination = {
  role: string;
  wanted: string;
  firstLogin: boolean;
  mustChangePassword?: boolean;
};

export function destinationAfterLogin({
  role,
  wanted,
  firstLogin,
  mustChangePassword,
}: LoginDestination): string {
  if (role === "employee" && mustChangePassword) return "/me/change-password";
  if (role === "employee" && firstLogin) return "/me/preparing";
  const home = HOME[role] ?? "/";
  const area = role === "approver" ? "/approver" : home;
  return wanted === home || wanted.startsWith(`${area}/`) ? wanted : home;
}

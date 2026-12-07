// 🔑 Extra permissions an Admin granted to this user (server enforces; this only shows buttons).
export function hasPerm(user, key) {
  if (!user) return false;
  if (user.role === 'admin') return true;
  return Array.isArray(user.extra_perms) && user.extra_perms.includes(key);
}

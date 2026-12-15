import { LogOut } from "lucide-react";
import { api } from "../../api";
import { useAuthStatus } from "../../api/hooks";
import { en } from "../../copy/en";
import { openPage } from "../../lib/nav";
import styles from "../ThemeToggle/ThemeToggle.module.css";

/** Shown only when the server has a password (`llmops password`). */
export function SignOut() {
  const auth = useAuthStatus();
  if (!auth.data?.required) return null;
  return (
    <button
      type="button"
      className={styles.toggle}
      onClick={() => {
        void api
          .logout()
          .catch(() => undefined)
          .then(() => openPage(`${import.meta.env.BASE_URL}login`));
      }}
    >
      <LogOut aria-hidden="true" className={styles.icon} strokeWidth={1.75} />
      {en.shell.signOut}
    </button>
  );
}

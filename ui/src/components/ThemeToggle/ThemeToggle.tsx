import { Moon, Sun } from "lucide-react";
import { useState } from "react";
import { en } from "../../copy/en";
import { saveTheme, storedTheme, systemTheme, type Theme } from "../../lib/theme";
import styles from "./ThemeToggle.module.css";

export function ThemeToggle() {
  const [theme, setTheme] = useState<Theme>(() => storedTheme() ?? systemTheme());
  const next: Theme = theme === "dark" ? "light" : "dark";
  const Icon = next === "dark" ? Moon : Sun;
  return (
    <button
      type="button"
      className={styles.toggle}
      onClick={() => {
        saveTheme(next);
        setTheme(next);
      }}
    >
      <Icon aria-hidden="true" className={styles.icon} strokeWidth={1.75} />
      {next === "dark" ? en.shell.themeToDark : en.shell.themeToLight}
    </button>
  );
}

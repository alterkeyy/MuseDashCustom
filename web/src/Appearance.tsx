import {
  createContext,
  useContext,
  useEffect,
  useLayoutEffect,
  useState,
  type ReactNode,
} from "react";
import {
  defaults,
  keyPair,
  preferenceKey,
  restorePreferences,
  themeName,
  type Preferences,
  type Scheme,
} from "./preferences";

function load() {
  try {
    return restorePreferences(localStorage.getItem(preferenceKey));
  } catch {
    return { ...defaults };
  }
}
type Preview = Pick<Preferences, "theme" | "reduceMotion">;
type Display = {
  preferences: Preferences;
  keys: string;
  scheme: Scheme;
  show: (appearance: Preview | null) => void;
  save: (next: Preferences) => boolean;
};
const Context = createContext<Display | null>(null);
export function useAppearance() {
  const display = useContext(Context);
  if (!display) throw new Error("缺少界面偏好上下文");
  return display;
}
export function Appearance({ children }: { children: ReactNode }) {
  const [preferences, apply] = useState(load);
  const [preview, show] = useState<Preview | null>(null);
  const [system] = useState(() => matchMedia("(prefers-color-scheme: light)"));
  const [systemLight, setSystemLight] = useState(system.matches);
  const { theme, reduceMotion } = preview ?? preferences;
  const scheme = themeName(theme, systemLight);
  useEffect(() => {
    const update = () => setSystemLight(system.matches);
    system.addEventListener("change", update);
    return () => system.removeEventListener("change", update);
  }, [system]);
  useLayoutEffect(() => {
    document.documentElement.dataset.theme = scheme;
    document.documentElement.dataset.motion = reduceMotion
      ? "reduced"
      : "system";
  }, [scheme, reduceMotion]);
  function save(next: Preferences) {
    // Rebuild from the allowlist even if the draft came from another version.
    const clean = restorePreferences(JSON.stringify(next));
    apply(clean);
    show(null);
    try {
      localStorage.setItem(preferenceKey, JSON.stringify(clean));
      return true;
    } catch {
      return false;
    }
  }
  return (
    <Context.Provider
      value={{ preferences, keys: keyPair(preferences), scheme, show, save }}
    >
      {children}
    </Context.Provider>
  );
}

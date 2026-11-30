// Usado SOMENTE no ambiente sem internet (sem @types/react). Com `npm install`, use `npm run typecheck`.
declare namespace React {
  type ReactNode = any; type ReactElement<P = any> = any; type FormEvent = any; type KeyboardEvent = any;
  type InputHTMLAttributes<T> = { [k: string]: any }; type SelectHTMLAttributes<T> = { [k: string]: any };
  type TextareaHTMLAttributes<T> = { [k: string]: any }; type ButtonHTMLAttributes<T> = { [k: string]: any };
  interface Context<T> { Provider: any }
  function useState<T = any>(v?: T | (() => T)): [T, (v: T | ((p: T) => T)) => void];
  function useEffect(f: () => any, d?: any[]): void;
  function useMemo<T>(f: () => T, d: any[]): T;
  function useRef<T>(v: T): { current: T };
  function useRef<T = any>(v?: T | null): { current: T | null };
  function useLayoutEffect(f: () => any, d?: any[]): void;
  function useId(): string;
  function useCallback<T>(f: T, d: any[]): T;
  function createContext<T>(v: T): Context<T>;
  function useContext<T>(c: Context<T>): T;
  function useSyncExternalStore<T>(s: (cb: () => void) => () => void, g: () => T): T;
  function cloneElement(e: any, p: any): any;
  const StrictMode: any;
}
declare module "react" { export = React; }
declare module "react/jsx-runtime" { export const jsx: any; export const jsxs: any; export const Fragment: any; }
declare module "react-dom/client" { export function createRoot(e: Element): { render(n: any): void; unmount(): void }; }
declare module "*.css";
declare namespace JSX { interface IntrinsicElements { [k: string]: any } type Element = any; interface ElementChildrenAttribute { children: {} } interface IntrinsicAttributes { key?: any } }

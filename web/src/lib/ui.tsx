/** The few building blocks that all pages of the dashboard share. */

import { useId, type ReactNode } from "react";

type FieldProps = {
  label: string;
  value: string;
  onChange: (value: string) => void;
  type?: "text" | "email" | "password" | "date";
  autoComplete?: string;
  autoFocus?: boolean;
  required?: boolean;
  minLength?: number;
  maxLength?: number;
  hint?: string;
};

const BOX = "h-12 w-full rounded-md border border-input bg-card px-3 py-2 focus:border-ring";

export function Field({ label, onChange, hint, required = true, ...input }: FieldProps) {
  const id = useId();
  return (
    <div>
      <label htmlFor={id} className="mb-1 block font-semibold">
        {label}
      </label>
      <input
        {...input}
        id={id}
        required={required}
        aria-describedby={hint ? `${id}-hint` : undefined}
        onChange={(event) => onChange(event.target.value)}
        className={BOX}
      />
      {hint && (
        <p id={`${id}-hint`} className="mt-1 text-sm">
          {hint}
        </p>
      )}
    </div>
  );
}

type SelectProps<Value extends string> = {
  label: string;
  value: Value;
  options: Record<Value, string>;
  required?: boolean;
  onChange: (value: Value) => void;
};

export function Select<Value extends string>(props: SelectProps<Value>) {
  const id = useId();
  return (
    <div>
      <label htmlFor={id} className="mb-1 block font-semibold">
        {props.label}
      </label>
      <select
        id={id}
        required={props.required}
        value={props.value}
        onChange={(event) => props.onChange(event.target.value as Value)}
        className={BOX}
      >
        {Object.entries<string>(props.options).map(([value, text]) => (
          <option key={value} value={value}>
            {text}
          </option>
        ))}
      </select>
    </div>
  );
}

type ButtonProps = {
  children: ReactNode;
  onClick?: () => void;
  busy?: boolean;
  autoFocus?: boolean;
  look?: "main" | "quiet" | "danger";
};

const BUTTON_COLORS = {
  main: "bg-primary text-primary-foreground hover:bg-primary/90",
  quiet: "border border-input bg-card hover:bg-muted/40",
  danger: "border border-destructive bg-card text-destructive-text hover:bg-destructive/10",
};

/** Without onClick, it sends the form around it. */
export function Button({ children, onClick, busy, autoFocus, look = "main" }: ButtonProps) {
  return (
    <button
      autoFocus={autoFocus}
      type={onClick ? "button" : "submit"}
      onClick={onClick}
      disabled={busy}
      className={`rounded-md px-5 py-2.5 text-base font-semibold shadow-sm disabled:opacity-60 ${BUTTON_COLORS[look]}`}
    >
      {children}
    </button>
  );
}

/** Always there, so a screen reader notices when the text appears. */
export function ProblemNote({ text }: { text: string }) {
  return (
    <p role="alert" className="font-semibold text-destructive-text empty:hidden">
      {text}
    </p>
  );
}

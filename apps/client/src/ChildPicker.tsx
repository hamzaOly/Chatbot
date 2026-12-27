import type { Child } from "./api";
import type { TextKey } from "./i18n";
import { firstName } from "./understand";

type Translate = (key: TextKey, values?: Record<string, string>) => string;

/** First names are enough inside a family, unless two children share one. */
export function shortName(child: Child, children: Child[]) {
  const first = firstName(child.name);
  return children.some((other) => other !== child && firstName(other.name) === first) ? child.name : first;
}

/** The number of new messages beside a name. Screen readers hear what it counts. */
export function Count({ value = 0, t }: { value?: number; t: Translate }) {
  if (!value) return null;
  return (
    <>
      {" "}<span className="count" aria-hidden="true">{value}</span>
      <span className="spoken">{t("newMessages", { count: String(value) })}</span>
    </>
  );
}

/** Choose one of the family's children. Each shows the number of new messages about them. */
export function ChildPicker({ children, selected, unread, onSelect, t }: {
  children: Child[]; selected: Child; unread: Record<string, number>; onSelect: (id: string) => void; t: Translate;
}) {
  return (
    <fieldset>
      <legend>{t("chooseChild")}</legend>
      {children.map((item) => (
        <label key={item.child_id} className="child">
          <input
            type="radio" name="child" value={item.child_id}
            checked={item === selected} onChange={() => onSelect(item.child_id)}
          />
          <span dir="auto">{shortName(item, children)}<Count value={unread[item.child_id]} t={t} /></span>
        </label>
      ))}
    </fieldset>
  );
}

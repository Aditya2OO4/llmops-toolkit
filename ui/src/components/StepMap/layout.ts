// Where each step goes in the picture (docs/APP_MAP.md section 4.1, option B). A pure function:
// the same steps and arrows always give the same places, and it never hangs on a loop in the data.

export interface Place {
  id: string;
  col: number; // 0 = the steps nobody called (where work starts), then what they start, and so on
  row: number; // position inside the column, top to bottom
}

export interface Link {
  from: string;
  to: string;
  back: boolean; // part of a loop: not drawn, still listed in the details text
}

export interface Layout {
  places: Place[];
  links: Link[];
  columns: number;
  rows: number; // the tallest column
}

interface Arrow {
  from: string;
  to: string;
}

/** Arrows that close a loop (found with a depth-first walk in input order). */
function backEdges(ids: string[], out: Map<string, string[]>): Set<string> {
  const state = new Map<string, 1 | 2>(); // 1 = on the current path, 2 = finished
  const back = new Set<string>();
  for (const root of ids) {
    if (state.has(root)) continue;
    const stack: [string, number][] = [[root, 0]];
    state.set(root, 1);
    while (stack.length > 0) {
      const top = stack[stack.length - 1] as [string, number];
      const next = (out.get(top[0]) ?? [])[top[1]];
      top[1] += 1;
      if (next === undefined) {
        state.set(top[0], 2);
        stack.pop();
      } else if (state.get(next) === 1) {
        back.add(`${top[0]}\n${next}`);
      } else if (!state.has(next)) {
        state.set(next, 1);
        stack.push([next, 0]);
      }
    }
  }
  return back;
}

export function layout(ids: string[], arrows: Arrow[]): Layout {
  const known = new Set(ids);
  const seen = new Set<string>();
  const edges = arrows.filter((a) => {
    const key = `${a.from}\n${a.to}`;
    const ok = known.has(a.from) && known.has(a.to) && a.from !== a.to && !seen.has(key);
    seen.add(key);
    return ok;
  });
  const out = new Map<string, string[]>();
  for (const e of edges) out.set(e.from, [...(out.get(e.from) ?? []), e.to]);
  const loops = backEdges(ids, out);
  const dag = edges.filter((e) => !loops.has(`${e.from}\n${e.to}`));

  // Longest path from a starting point: every arrow of the DAG then points to the right.
  const parents = new Map<string, string[]>();
  const indegree = new Map(ids.map((id) => [id, 0]));
  for (const e of dag) {
    parents.set(e.to, [...(parents.get(e.to) ?? []), e.from]);
    indegree.set(e.to, (indegree.get(e.to) ?? 0) + 1);
  }
  const col = new Map<string, number>();
  const queue = ids.filter((id) => indegree.get(id) === 0);
  for (const id of queue) col.set(id, 0);
  for (let i = 0; i < queue.length; i += 1) {
    const id = queue[i] as string;
    for (const e of dag.filter((d) => d.from === id)) {
      col.set(e.to, Math.max(col.get(e.to) ?? 0, (col.get(id) ?? 0) + 1));
      indegree.set(e.to, (indegree.get(e.to) ?? 0) - 1);
      if (indegree.get(e.to) === 0) queue.push(e.to);
    }
  }

  // Inside a column: steps whose callers sit higher come higher; ties keep the order they came in.
  const rank = new Map(ids.map((id, i) => [id, i]));
  const row = new Map<string, number>();
  const columns = Math.max(0, ...ids.map((id) => col.get(id) ?? 0)) + 1;
  const places: Place[] = [];
  let rows = 0;
  for (let c = 0; c < columns; c += 1) {
    const members = ids.filter((id) => (col.get(id) ?? 0) === c);
    const key = (id: string) => {
      const above = (parents.get(id) ?? []).map((p) => row.get(p) ?? 0);
      return above.length ? above.reduce((a, b) => a + b, 0) / above.length : Number.POSITIVE_INFINITY;
    };
    members.sort((a, b) => key(a) - key(b) || (rank.get(a) as number) - (rank.get(b) as number));
    members.forEach((id, r) => {
      row.set(id, r);
      places.push({ id, col: c, row: r });
    });
    rows = Math.max(rows, members.length);
  }
  const links = edges.map((e) => ({ ...e, back: loops.has(`${e.from}\n${e.to}`) }));
  return { places, links, columns, rows };
}

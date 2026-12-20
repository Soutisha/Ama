export const DEFAULT_TABLES = [
  { id: 'T1', label: 'T1', capacity: 50, zone: 'warm', wheelchair_accessible: false, x: 16, y: 26 },
  { id: 'T2', label: 'T2', capacity: 50, zone: 'warm', wheelchair_accessible: false, x: 18, y: 54 },
  { id: 'T3', label: 'T3', capacity: 50, zone: 'warm', wheelchair_accessible: true,  x: 16, y: 80 },
  { id: 'T4', label: 'T4', capacity: 50, zone: 'center', wheelchair_accessible: false, x: 40, y: 40 },
  { id: 'T5', label: 'T5', capacity: 50, zone: 'center', wheelchair_accessible: true,  x: 40, y: 74 },
  { id: 'T6', label: 'T6', capacity: 50, zone: 'center', wheelchair_accessible: false, x: 60, y: 40 },
  { id: 'T7', label: 'T7', capacity: 50, zone: 'draught', wheelchair_accessible: false, x: 82, y: 78 },
  { id: 'T8', label: 'T8', capacity: 50, zone: 'draught', wheelchair_accessible: true,  x: 82, y: 26 },
];

const FAMILIES = [
  'Sharma', 'Verma', 'Patel', 'Iyer', 'Mukherjee', 'Kapoor',
  'Singh', 'Chatterjee', 'Nair', 'Rao', 'Gupta', 'Bose',
];
const DIETS = ['Veg', 'Non-Veg', 'Jain'];

export function generateSampleGuests(count = 400) {
  const guests = [
    {
      id: 'G001', name: 'Uncle A (Rajesh Sharma)', family: 'Sharma',
      elderly: false, wheelchair: false, diet: 'Veg', conflict_with: ['G002'], rsvp: 'confirmed',
    },
    {
      id: 'G002', name: 'Uncle B (Suresh Verma)', family: 'Verma',
      elderly: false, wheelchair: false, diet: 'Non-Veg', conflict_with: ['G001'], rsvp: 'confirmed',
    },
  ];
  for (let i = 3; i <= count; i++) {
    const fam = FAMILIES[(i * 7) % FAMILIES.length];
    const elderly = i <= 56;
    const wheelchair = (i >= 57 && i <= 62) || i === 10 || i === 22 || i === 34;
    const diet = (fam === 'Patel' || fam === 'Gupta') && i % 2 === 0
      ? 'Jain'
      : (i % 3 !== 0 ? 'Veg' : 'Non-Veg');
    guests.push({
      id: `G${String(i).padStart(3, '0')}`,
      name: `${fam} Guest ${i}`,
      family: fam,
      elderly,
      wheelchair,
      diet,
      conflict_with: [],
      rsvp: 'confirmed',
    });
  }
  return guests;
}

export function solveSeating(guests, constraints = {}, previousAssignments = {}) {
  const activeGuests = guests.filter((g) => g.rsvp !== 'cancelled');
  const c = {
    elders_warm_zone: true,
    wheelchair_access: true,
    uncle_separation: true,
    dietary_grouping: true,
    family_grouping: true,
    ...constraints,
  };
  const tableMap = Object.fromEntries(DEFAULT_TABLES.map((t) => [t.id, t]));
  const tableGuests = Object.fromEntries(DEFAULT_TABLES.map((t) => [t.id, []]));
  const assignments = {};
  let movedCount = 0;

  const canPlace = (g, tid) => {
    const t = tableMap[tid];
    if (tableGuests[tid].length >= t.capacity) return false;
    if (c.elders_warm_zone && g.elderly && t.zone !== 'warm') return false;
    if (c.wheelchair_access && g.wheelchair && !t.wheelchair_accessible) return false;
    if (c.uncle_separation) {
      const conflicts = new Set(g.conflict_with || []);
      for (const o of tableGuests[tid]) {
        if (conflicts.has(o.id) || (o.conflict_with || []).includes(g.id)) return false;
      }
    }
    return true;
  };

  const scoreTable = (g, tid) => {
    const t = tableMap[tid];
    const occ = tableGuests[tid];
    let score = 0;
    if (previousAssignments[g.id] === tid) score += 50;
    if (c.family_grouping) score += occ.filter((o) => o.family === g.family).length * 4;
    if (c.dietary_grouping) score += occ.filter((o) => o.diet === g.diet).length * 2;
    if (c.elders_warm_zone && !g.elderly && t.zone === 'warm') score -= 10;
    score -= (occ.length / t.capacity) * 5;
    return score;
  };

  const sorted = [...activeGuests].sort((a, b) => {
    const pa = (a.conflict_with?.length ? 0 : 1) * 100 + (a.wheelchair ? 0 : 1) * 10 + (a.elderly ? 0 : 1);
    const pb = (b.conflict_with?.length ? 0 : 1) * 100 + (b.wheelchair ? 0 : 1) * 10 + (b.elderly ? 0 : 1);
    if (pa !== pb) return pa - pb;
    return a.family.localeCompare(b.family) || a.id.localeCompare(b.id);
  });

  let unplacedCount = 0;
  for (const g of sorted) {
    let candidates = DEFAULT_TABLES.map((t) => t.id).filter((tid) => canPlace(g, tid));
    if (!candidates.length) {
      candidates = DEFAULT_TABLES.map((t) => t.id).filter((tid) => tableGuests[tid].length < tableMap[tid].capacity);
    }
    if (!candidates.length) {
      unplacedCount += 1;
      continue;
    }
    const best = candidates.reduce((acc, tid) => (scoreTable(g, tid) > scoreTable(g, acc) ? tid : acc), candidates[0]);
    tableGuests[best].push(g);
    assignments[g.id] = best;
    if (previousAssignments[g.id] && previousAssignments[g.id] !== best) movedCount += 1;
  }

  const eldersTotal = activeGuests.filter((g) => g.elderly).length;
  const eldersInWarm = activeGuests.filter((g) => g.elderly && tableMap[assignments[g.id]]?.zone === 'warm').length;
  const wheelchairTotal = activeGuests.filter((g) => g.wheelchair).length;
  const wheelchairOk = activeGuests.filter((g) => g.wheelchair && tableMap[assignments[g.id]]?.wheelchair_accessible).length;
  const uncleATable = assignments.G001 || '—';
  const uncleBTable = assignments.G002 || '—';
  const uncleSeparated = uncleATable !== uncleBTable;

  const tables = DEFAULT_TABLES.map((t) => {
    const gs = tableGuests[t.id];
    const famMap = {};
    const dietCounts = Object.fromEntries(DIETS.map((d) => [d, 0]));
    for (const g of gs) {
      famMap[g.family] = (famMap[g.family] || 0) + 1;
      dietCounts[g.diet] = (dietCounts[g.diet] || 0) + 1;
    }
    const topFamilies = Object.entries(famMap).sort((a, b) => b[1] - a[1]).slice(0, 3).map(([k, v]) => `${k} (${v})`);
    return {
      ...t,
      occupied: gs.length,
      elderly_count: gs.filter((g) => g.elderly).length,
      wheelchair_count: gs.filter((g) => g.wheelchair).length,
      diet_counts: dietCounts,
      top_families: topFamilies,
      guests: gs,
    };
  });

  return {
    total_guests: activeGuests.length,
    total_tables: DEFAULT_TABLES.length,
    all_hard_constraints_satisfied:
      unplacedCount === 0 &&
      (!c.elders_warm_zone || eldersInWarm === eldersTotal) &&
      (!c.wheelchair_access || wheelchairOk === wheelchairTotal) &&
      (!c.uncle_separation || uncleSeparated),
    unplaced_count: unplacedCount,
    moved_count: movedCount,
    insights: {
      elderly_total: eldersTotal,
      elderly_in_warm: eldersInWarm,
      wheelchair_total: wheelchairTotal,
      wheelchair_ok: wheelchairOk,
      wheelchair_tables: DEFAULT_TABLES.filter((t) => t.wheelchair_accessible).length,
      uncle_a_table: uncleATable,
      uncle_b_table: uncleBTable,
      uncle_separated: uncleSeparated,
      avg_fill: (activeGuests.length / DEFAULT_TABLES.length).toFixed(1),
    },
    tables,
    assignments,
  };
}

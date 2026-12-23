type AnimalIdentity = { name: string; tag?: string | null };

/** Recupera o nome nos cadastros que usavam o próprio brinco no campo Nome. */
export function animalGivenName({ name, tag }: AnimalIdentity): string {
  const trimmed = name.trim();
  const code = tag?.trim();
  if (!code) return trimmed;
  if (trimmed === code || trimmed.toLowerCase() === `brinco ${code.toLowerCase()}`) return '';
  if (/^\d+$/.test(code) && trimmed.startsWith(`${code} `)) {
    return trimmed.slice(code.length).trim().replace(/^-\s+/, '');
  }
  return trimmed;
}

export function animalLabel(animal: AnimalIdentity): string {
  return [animal.tag?.trim(), animalGivenName(animal)].filter(Boolean).join(' - ');
}

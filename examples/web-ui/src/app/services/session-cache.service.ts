interface CacheEntry<T> {
  value: T;
  ts: number;
}

interface CacheStore<T> {
  entries: Record<string, CacheEntry<T>>;
}

export class SessionCacheService<T> {
  private readonly maxEntries: number;

  constructor(private readonly prefix: string, maxEntries = 0) {
    this.maxEntries = maxEntries;
  }

  get(userId: string): T | null;
  get(userId: string, entryKey: string): T | null;
  get(userId: string, entryKey?: string): T | null {
    if (entryKey !== undefined) {
      return this.getEntry(userId, entryKey);
    }
    const raw = localStorage.getItem(this.buildKey(userId));
    if (!raw) return null;
    try {
      return JSON.parse(raw) as T;
    } catch {
      return null;
    }
  }

  set(userId: string, value: T): void;
  set(userId: string, value: T, entryKey: string): void;
  set(userId: string, value: T, entryKey?: string): void {
    if (entryKey !== undefined) {
      this.setEntry(userId, entryKey, value);
      return;
    }
    localStorage.setItem(this.buildKey(userId), JSON.stringify(value));
  }

  clear(): void {
    const keysToRemove: string[] = [];
    for (let i = 0; i < localStorage.length; i++) {
      const key = localStorage.key(i);
      if (key?.startsWith(this.prefix)) {
        keysToRemove.push(key);
      }
    }
    keysToRemove.forEach(key => localStorage.removeItem(key));
  }

  private getEntry(userId: string, entryKey: string): T | null {
    const store = this.loadStore(userId);
    if (!store) return null;
    const entry = store.entries[entryKey];
    if (!entry) return null;
    entry.ts = Date.now();
    this.saveStore(userId, store);
    return entry.value;
  }

  private setEntry(userId: string, entryKey: string, value: T): void {
    const store = this.loadStore(userId) ?? { entries: {} };
    if (this.maxEntries > 0 && !(entryKey in store.entries)) {
      const keys = Object.keys(store.entries);
      if (keys.length >= this.maxEntries) {
        const oldest = keys.reduce((a, b) =>
          store.entries[a].ts < store.entries[b].ts ? a : b
        );
        delete store.entries[oldest];
      }
    }
    store.entries[entryKey] = { value, ts: Date.now() };
    this.saveStore(userId, store);
  }

  private loadStore(userId: string): CacheStore<T> | null {
    const raw = localStorage.getItem(this.buildKey(userId));
    if (!raw) return null;
    try {
      return JSON.parse(raw) as CacheStore<T>;
    } catch {
      return null;
    }
  }

  private saveStore(userId: string, store: CacheStore<T>): void {
    localStorage.setItem(this.buildKey(userId), JSON.stringify(store));
  }

  private buildKey(userId: string): string {
    return `${this.prefix}${userId}`;
  }
}

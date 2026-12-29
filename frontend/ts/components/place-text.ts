/** What you type in the window for choosing a place. */
export interface Place {
    name: string;
    lat: number;
    lng: number;
}

/** Two numbers with decimals, as you copy them from another map: "51.2194, 4.4025", or with commas "51,2194 4,4025". */
export function readPoint(text: string): { lat: number; lng: number } | null {
    const found = /^\s*\(?(-?\d+[.,]\d+)\s*[,;\s]\s*(-?\d+[.,]\d+)\)?\s*$/.exec(text);
    if (!found) return null;
    const [lat, lng] = found.slice(1).map((part) => Number(part.replace(",", ".")));
    return Math.abs(lat) <= 90 && Math.abs(lng) <= 180 ? { lat, lng } : null;
}

/** A place you know, by its name. */
export function findPlace<T extends Place>(known: T[], text: string): T | undefined {
    const wanted = text.trim().toLocaleLowerCase();
    return known.find((place) => place.name.toLocaleLowerCase() === wanted);
}

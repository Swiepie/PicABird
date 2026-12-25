/** What the app provides at /website/data; see website.py. */

export interface Species {
    /** The scientific name is unique and serves as the key. */
    id: string;
    name: string;
    family: string;
    /** Does not count as a species. */
    hybrid: boolean;
}

export interface Location {
    /** The full location name from the export. */
    id: string;
    /** "Area - Sub-area" is split at the first " - ". */
    area: string;
    subarea: string;
}

export interface Sighting {
    id: number;
    speciesId: string;
    /** Empty only on Photos, for a photo without a sighting. */
    locationId: string;
    /** YYYY-MM-DD, or empty for a photo without a date. */
    date: string;
    /** HH:MM, or empty if no time was entered. */
    time: string;
    count: number;
    /** Empty for a sighting you entered yourself. */
    lat: number | null;
    lng: number | null;
}

/** A photo on your computer, or otherwise your online photo. */
export interface Photo {
    id: number;
    sightingId: number;
    small: string;
    large: string;
    /** The page in the app, or the one on the sightings website. */
    page: string;
    /** Approved, or put online. */
    good: boolean;
    heart: boolean;
    /** "p12" on your computer, "o501" online; for hearts and exporting. */
    key: string;
}

export interface Dataset {
    species: Species[];
    locations: Location[];
    sightings: Sighting[];
    photos: Photo[];
}

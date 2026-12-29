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
    /** Empty only on Photos and Map, for a photo without a sighting. */
    locationId: string;
    /** YYYY-MM-DD, or empty for a photo without a date. */
    date: string;
    /** HH:MM, or empty if no time was entered. */
    time: string;
    count: number;
    /** Empty for a sighting you entered yourself, unless its photo has a place. */
    lat: number | null;
    lng: number | null;
    /** The place comes from the photo, not from a sighting. */
    fromPhoto?: boolean;
    /** The name of a place you chose for the photo yourself; empty if you only chose a point. */
    chosenPlace?: string;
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

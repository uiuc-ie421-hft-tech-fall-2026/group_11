export interface AircraftRecord {
  hex: string;
  flight?: string;
  lat?: number;
  lon?: number;
  alt_baro?: number;
  gs?: number;
  track?: number;
}

export interface AircraftMessage {
  topic: "aircraft";
  data: {
    now: number; // epoch seconds
    messages: number; // total count
    aircraft: AircraftRecord[];
  };
}

export interface StatsMessage {
  topic: "stats";
  data: {
    latest: Record<string, any>;
    last1min: Record<string, any>;
    // …
  };
}

export type BackendMessage = AircraftMessage | StatsMessage;

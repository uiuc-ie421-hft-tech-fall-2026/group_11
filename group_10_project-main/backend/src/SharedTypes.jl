module SharedTypes

export POLL_INTERVAL, FT2M, KN2MS, R, FETCH_CMD, ENDPOINTS, AircraftState

using DotEnv
DotEnv.load!()

const POLL_INTERVAL = 0.5  # seconds
const FT2M = 0.3048
const KN2MS = 0.5144444
const R = 6378137

# dump1090 settings
const FETCH_CMD = ["ssh", ENV["SSH_CMD"], "cat", ENV["JSON_PATH"]]
const ENDPOINTS = ["receiver.json", "aircraft.json", "stats.json"]

mutable struct AircraftState
    lat::Union{Nothing,Float64}
    lon::Union{Nothing,Float64}
    alt::Union{Nothing,Float64}
    vel::Union{Nothing,Float64}
    track::Union{Nothing,Float64}
    vert_rate::Union{Nothing,Float64}
    future_lat::Union{Nothing,Float64}
    future_lon::Union{Nothing,Float64}
    future_alt::Union{Nothing,Float64}
    last_update::Float64
end

end
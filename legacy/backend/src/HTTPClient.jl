"""
    HTTPClient

A module for connecting to dump1090 and forwarding aircraft data via WebSockets.
"""
module HTTPClient

export start_server

using HTTP
using JSON3
using DotEnv

using ..SharedTypes
using ..Processing

function __init__()
    Base.exit_on_sigint(false)
end

"""
    fetch_dump1090_data(endpoint)

Fetch data from dump1090 at the specified endpoint.
"""
function fetch_dump1090_data(endpoint)
    try
        return copy(JSON3.read(Cmd(vcat(FETCH_CMD[1:end-1], FETCH_CMD[end] * endpoint))))
    catch e
        @warn "Error fetching dump1090 data: $e"
        return nothing
    end
end

"""
    reset_state!(statee::AircraftState)

Reset an aircraft state after forwarding to
the frontend.
"""
function reset_state!(state::AircraftState)
    state.lat = nothing
    state.lon = nothing
    state.alt = nothing
    state.vel = nothing
    state.track = nothing
    state.vert_rate = nothing
    state.future_lat = nothing
    state.future_lon = nothing
    state.future_alt = nothing
end

"""
    send_msg(msg::String, ws::WebSockets.WebSocket)

Send an individual message to the frontend.
"""
function send_msg(msg::String, ws::WebSockets.WebSocket)
    try
        WebSockets.send(ws, msg)
    catch e
        @warn "Error sending message to frontend: $e"
    end
end

"""
    process_message!(icao::String, msg::Dict{Symbol, Any}, states::Dict{String, AircraftState})

Process an individual ADS-B message.
"""
function process_message!(timestamp::Float64, icao::String, msg::Dict{Symbol,Any}, states::Dict{String,AircraftState}, ws::WebSockets.WebSocket)
    state::AircraftState = get!(states, icao) do
        AircraftState(nothing, nothing, nothing, nothing, nothing, nothing, nothing, nothing, nothing, timestamp)
    end

    if haskey(msg, :lat)
        state.lat = msg[:lat]
    end

    if haskey(msg, :lon)
        state.lon = msg[:lon]
    end

    if haskey(msg, :alt_geom)
        state.alt = msg[:alt_geom] * FT2M
    elseif haskey(msg, :alt_baro)
        state.alt = msg[:alt_baro] * FT2M
    end

    if haskey(msg, :gs)
        state.vel = msg[:gs] * KN2MS
    end

    if haskey(msg, :track)
        state.track = msg[:track]
    end

    if haskey(msg, :geom_rate)
        state.vert_rate = msg[:geom_rate] * FT2M * 60.0
    elseif haskey(msg, :baro_rate)
        state.vert_rate = msg[:baro_rate] * FT2M * 60.0
    end

    state.last_update = timestamp

    if !isnothing(state.lat) && !isnothing(state.lon) && !isnothing(state.alt) && !isnothing(state.vel) && !isnothing(state.track) && !isnothing(state.vert_rate)
        state.future_lat, state.future_lon, state.future_alt = predict_position(state)
        send_msg(JSON3.write(state), ws)
        reset_state!(state)
    end
end

"""
    process_messages(states::Dict{String,AircraftState})

Fetch and process messages from dump1090.
"""
function process_messages!(states::Dict{String,AircraftState}, ws::WebSockets.WebSocket)
    data = fetch_dump1090_data(ENDPOINTS[2])
    timestamp = data[:now]
    for msg in data[:aircraft]
        try
            process_message!(timestamp, msg[:hex], msg, states, ws)
        catch e
            @warn "Failed to process message: $e"
        end
    end
end

"""
    start_server(states::Dict{String,AircraftState})

Start websockets server and event loop.
"""
function start_server(states::Dict{String,AircraftState})
    WebSockets.listen("127.0.0.1", 8080) do ws
        while true
            try
                process_messages!(states, ws)
                sleep(POLL_INTERVAL)
            catch e
                @warn "WebSocket error: $e"
                break
            end
        end
    end
end

function start_server()
    states = Dict{String,AircraftState}()
    start_server(states)
end

end # module
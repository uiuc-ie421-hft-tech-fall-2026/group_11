module Processing

using ..SharedTypes

function predict_position(state::AircraftState, dt=3)
    d = state.vel * dt
    lat_r = deg2rad(state.lat)
    lon_r = deg2rad(state.lon)
    track_angle = deg2rad(state.track)

    nlat = lat_r + (d * cos(track_angle)) / R
    nlon = lon_r + (d * sin(track_angle)) / (R * cos(lat_r))

    (rad2deg(nlat), rad2deg(nlon), state.alt + state.vert_rate * dt)
end

export predict_position

end
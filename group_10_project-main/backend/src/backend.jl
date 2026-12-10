module backend

export start_server

# Import the HTTPClient module (for dump1090)
include("SharedTypes.jl")
include("Processing.jl")
include("HTTPClient.jl")

using .SharedTypes
using .Processing
using .HTTPClient

end
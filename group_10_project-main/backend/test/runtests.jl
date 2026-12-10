using Test
using backend
using JSON3
using HTTP.WebSockets
using backend


@testset "WebSocket Server" begin
    server_task = @async start_server()

    cd("..")
    WebSockets.open("ws://127.0.0.1:8080") do ws
        for msg in ws
            try
                JSON3.pretty(msg)
            catch e
                break
                close(ws)
            end
        end
        sleep(0.2)
    end
end

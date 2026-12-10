import React, { useEffect, useState } from 'react';

const WebSocketComponent = () => {
    const [socket, setSocket] = useState(null);
    const [connected, setConnected] = useState(false);
    const [messages, setMessages] = useState([]);
    const [inputMessage, setInputMessage] = useState('');

    // Connect to WebSocket on component mount
    useEffect(() => {
        // Create WebSocket connection to Julia backend
        const ws = new WebSocket('ws://localhost:8080/ws');

        ws.onopen = () => {
            console.log('Connected to Julia WebSocket server');
            setConnected(true);

            // Send initial ping message
            ws.send(JSON.stringify({
                type: 'ping',
                data: {}
            }));
        };

        ws.onmessage = (event) => {
            try {
                const message = JSON.parse(event.data);
                console.log('Received message:', message);

                // Add received message to messages list
                setMessages(prevMessages => [...prevMessages, message]);

                // Handle specific message types
                if (message.type === 'data') {
                    // Process data message
                    console.log('Received data:', message.data);
                }
            } catch (error) {
                console.error('Error parsing message:', error);
            }
        };

        ws.onclose = () => {
            console.log('Disconnected from WebSocket server');
            setConnected(false);
        };

        ws.onerror = (error) => {
            console.error('WebSocket error:', error);
        };

        setSocket(ws);

        // Clean up WebSocket connection when component unmounts
        return () => {
            if (ws) {
                ws.close();
            }
        };
    }, []);

    // Send a message to the Julia server
    const sendMessage = () => {
        if (socket && connected && inputMessage) {
            const message = {
                type: 'getData',
                data: { message: inputMessage }
            };

            socket.send(JSON.stringify(message));
            setInputMessage('');
        }
    };

    return (
        <div className="websocket-container">
            <h3>WebSocket Connection Status: {connected ? 'Connected' : 'Disconnected'}</h3>

            <div className="message-input">
                <input
                    type="text"
                    value={inputMessage}
                    onChange={(e) => setInputMessage(e.target.value)}
                    placeholder="Enter message to send"
                />
                <button onClick={sendMessage} disabled={!connected}>Send</button>
            </div>

            <div className="messages">
                <h4>Messages:</h4>
                <ul>
                    {messages.map((msg, index) => (
                        <li key={index}>
                            {msg.type}: {JSON.stringify(msg.data)}
                        </li>
                    ))}
                </ul>
            </div>
        </div>
    );
};

export default WebSocketComponent;
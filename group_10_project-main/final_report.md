

## **Hesperus**

Hesperus is the Evening Star in Greek mythology, providing guidance in the night. This project aims to provide guidance and transparency in aircraft guidance. We created a platform to visualize and track planes with ADS-B messages received through an RTL-SDR device.


## **Team:**

<img src="images/ProfilePhoto_1.jpeg" alt="Derek Warner Photo" width="70"/>

### Derek Warner - Project Lead
I am an engineering physics major with a specialization in computational physics, and a minor in computer science at the University of Illinois Urbana-Champaign class of 2025. I have extensive academic experience in computer science, advanced math and physics (and also Italian!), with a special interest in high performance computing and data science/engineering. I am practiced prominently in Python, Rust and Julia development, but I am capable also in C++ and Typescript/Javascript -- with the hope to learn many more! I have an extensive history in academic research, and I am an upcoming software engineer at Acorns.

Feel free to contact me anytime!
Contact: derekw3@illinois.edu
[LinkedIn](https://www.linkedin.com/in/dwarbler/)
[GitHub](https://github.com/dwarbler)


<img src="images/IMG_8159.jpeg" alt="Vani Ramesh Photo" width="70"/>

### Vani Ramesh
Hi! I'm Vani, a computer science major with a minor in statistics at UIUC. I'm interested in web and app development, as well as machine learning, and outsided of academics I'm involved with several environmental initiatives. In the past I've applied my coding background to impactful issues I'm passionate about, creating a sustainability app with 1000+ users and websites with 10000+ page viewers. I'm planning to graduate with my bachelors in May 2026, and am open to both internships and full-time roles.

Contact: vanir2@illinois.edu
Portfolio: https://www.vaniramesh.com/
LinkedIn: https://www.linkedin.com/in/vani-ramesh/
Github: https://github.com/share-a-byte

<img src = "images/SirihaasaNallamothucasual.jpg" alt = "sirihaasa photo" width = "70" />

### Sirihaasa Nallamothu
I'm Sirihaasa, a Computer Science major with a minor in statistics and Hoeft Tech & Management at UIUC. I'm interested in machine learning, health technology, signal analysis, and full stack development. I run my own chronic illness research study where I collect data on POTS patients and build ML models for analysis (paper to be published in IEEE).
My exepcted graduation is in May 2027, but I'm open to part time internships during the school year and summer internships. 

Contact: sn37@illinois.edu
[LinkedIn](https://www.linkedin.com/in/sirihaasa-nallamothu-153a291aa/)
[GitHub](https://github.com/SirihaasaNallamothu28)

<img src = "images/Headshot.png" alt = "Swetha Yegappan Photo" width = "70" />

### Swetha Yegappan
Hi! I'm Swetha, a sophomore at the University of Illinois Urbana-Champaign, majoring in Computer Science and Economics. I'm passionate about quantitative trading and development as a career, and I’m exploring this path through both academic and industry experiences. Currently, I’m conducting research in algorithmic game theory, completing a data science co-op, and will be joining a hedge fund as a quantitative research intern in Summer 2025. I expect to graduate in May 2027 and am open to opportunities beginning Fall 2025 or later!

Contact: swethay2@illinois.edu
LinkedIn: https://www.linkedin.com/in/swethayeg/ 
Github: https://github.com/swethay24



## **Description**

**Hesperus**—named after the Evening Star in Greek mythology—was historically seen as a guiding light in the night sky. Our project draws inspiration from this mythological symbol to create a modern guiding system for aircraft. Hesperus is a software platform that leverages the ADS-B (Automatic Dependent Surveillance–Broadcast) protocol to deliver a real-time, transparent, and secure flight tracking system without the typical vulnerability of large-scale possibly targetable flight tracking systems.

In addition to base airplane tracking system capabilities Hesperus offers a 3-dimensional view of aircraft with trajectory prediction and uncertainty propagation. Through the use of the aforementioned capabilities, one can view possible collisions before they happen, inaccuracies in broadcasted data, and more.

Hesperus uses Cesium to plot planes in a realistic 3D environment, rendering live aircraft data on a photorealistic globe. We sourced 3D aircraft models from online libraries, converted them to glTF format, and integrated them into Cesium to enhance visual detail and realism. These assets, combined with Cesium’s lighting, animation, and camera controls, allow for high-quality, immersive aircraft visualization in real time, over a map of the world. Users can click on planes, view it from all angles, watch the plane fly, and take advantage of the cone visualization systems implemented. Statistics about the plane flying are displayed on the left hand side of the screen. 

These features provide users with a robust framework for observing and analyzing aircraft movement. ADS-B tracking is a crucial technology in modern aviation, serving as the foundation for situational awareness, traffic control, and collision avoidance systems. Aircraft equipped with ADS-B transponders periodically broadcast their position, velocity, altitude, and identification data. The real-time nature of ADS-B data, combined with the precision and speed required for accurate aircraft modeling, creates a parallel with domains like high-frequency trading (HFT), where microsecond-level timing and signal fidelity are paramount. Just as HFT relies on clean, real-time market data to execute split-second trades, aircraft tracking systems depend on time-synchronized ADS-B signals to produce reliable spatial estimates and ensure airspace safety. In this sense, Hesperus functions as a high-frequency observer of the skies—receiving, processing, and visualizing a constant stream of signal data. The importance of this data pipeline cannot be overstated; whether for safety-critical operations, airspace research, or passive surveillance, the accurate and real-time nature of signal data is essential. 

Hesperus brings clarity and trust to this process, offering a GPS-independent means of aircraft monitoring backed by verifiable, physics-based modeling.


## **Tech Stack:**

The Hesperus system is composed of a carefully chosen suite of technologies that enable efficient signal decoding, high-performance computation, and real-time 3D visualization of aircraft. The core architecture is modular and built for both extensibility and responsiveness. RTL-SDR devices are connected to RaspberryPi devices to receive the raw ADS-B message data, then decoded by the FlightAware maintained fork of the program dump1090, commonly referred to as dump1090-fa. The now JSON formatted data is passed to the backend written in Julia, a scientific computing language chosen for its speed and suitability for numerical algorithms and high development speed in comparison to other high-performance languages such as Rust and C++. The frontend is developed using React, a modern JavaScript library for building responsive web interfaces, and integrates CesiumJS for rendering 3D geospatial visualizations. Cesium allows users to view real-time aircraft positions and movements on a virtual Earth, offering an intuitive understanding of live air traffic. Communication between the backend and frontend is facilitated through WebSockets, enabling a persistent, low-latency connection that supports real-time data updates without the need for polling. This end-to-end pipeline—from signal acquisition to frontend visualization—creates a powerful, real-time aircraft tracking system that is both extensible and GPS-independent.

Backend: Julia, Raspberry PI connection

Front end: React, HTML, Cesium Visualization

![Python](https://img.shields.io/badge/python-3670A0?style=for-the-badge&logo=python&logoColor=ffdd54) ![React](https://img.shields.io/badge/react-%2320232a.svg?style=for-the-badge&logo=react&logoColor=%2361DAFB) ![Julia](https://img.shields.io/badge/-Julia-9558B2?style=for-the-badge&logo=julia&logoColor=white)


## **Project structure:**

This system captures and processes real-time ADS-B aircraft signals using a Raspberry pi and Julia backend, then visualizes the data on an interactive 3D map via UDP web sockets and a React frontend with Cesium. The pipeline efficiently decodes, transmits, and displays aircraft positions, altitude, and velocity for live tracking. 
<img src = "images/lucid.png" alt = "lucid png"/>





## **Project overview:**
The project consists of ADS-B data acquisition, backend julia code, and front end plane tracking.  

## **Data Acquisition:**

ADS-B messages are outputted by nearly all high-altitude (>18,000 ft) aircraft and provide a variety of data about the current status of the aircraft. Through the use of an RTL-SDR (RTL Software Defined Radio) device, we are able to receive these messages and therefore access the data provided. Various programs are available for the message decoding, of which we decided to use the [FlightAware dump1090 fork](https://github.com/flightaware/dump1090) as it is the de facto standard being the most actively maintained version of the program. dump1090 receives the raw data directly from the RTL-SDR through the use of USB dongle access libraries and decodes them through standard ADS-B message decoding methods. For those interested, these methods can be found in detail at [The 1090MHz Riddle](https://mode-s.org/1090mhz/misc/preface.html). Data is then outputted in a JSON per-message format in the JSON output file specified by the –write-json command line flag. The data is then acquired by polling this file at a regular interval, in our case 0.5s, as the file is rewritten every second by dump1090. This file is of the form:



* now: the time this file was generated, in seconds since Jan 1 1970 00:00:00 GMT (the Unix epoch).
* messages: the total number of Mode S messages processed since dump1090 started.
* aircraft: an array of JSON objects, one per known aircraft. Each aircraft has the following keys. Keys will be omitted if data is not available.
    * hex: the 24-bit ICAO identifier of the aircraft, as 6 hex digits. The identifier may start with '~', this means that the address is a non-ICAO address (e.g. from TIS-B).
    * type: type of underlying message, one of:
        * adsb_icao: messages from a Mode S or ADS-B transponder, using a 24-bit ICAO address
        * adsb_icao_nt: messages from an ADS-B equipped "non-transponder" emitter e.g. a ground vehicle, using a 24-bit ICAO address
        * adsr_icao: rebroadcast of ADS-B messages originally sent via another data link e.g. UAT, using a 24-bit ICAO address
        * tisb_icao: traffic information about a non-ADS-B target identified by a 24-bit ICAO address, e.g. a Mode S target tracked by secondary radar
        * adsb_other: messages from an ADS-B transponder using a non-ICAO address, e.g. anonymized address
        * adsr_other: rebroadcast of ADS-B messages originally sent via another data link e.g. UAT, using a non-ICAO address
        * tisb_other: traffic information about a non-ADS-B target using a non-ICAO address
        * tisb_trackfile: traffic information about a non-ADS-B target using a track/file identifier, typically from primary or Mode A/C radar
    * flight: callsign, the flight name or aircraft registration as 8 chars (2.2.8.2.6)
    * alt_baro: the aircraft barometric altitude in feet
    * alt_geom: geometric (GNSS / INS) altitude in feet referenced to the WGS84 ellipsoid
    * gs: ground speed in knots
    * ias: indicated air speed in knots
    * tas: true air speed in knots
    * mach: Mach number
    * track: true track over ground in degrees (0-359)
    * track_rate: Rate of change of track, degrees/second
    * roll: Roll, degrees, negative is left roll
    * mag_heading: Heading, degrees clockwise from magnetic north
    * true_heading: Heading, degrees clockwise from true north
    * baro_rate: Rate of change of barometric altitude, feet/minute
    * geom_rate: Rate of change of geometric (GNSS / INS) altitude, feet/minute
    * squawk: Mode A code (Squawk), encoded as 4 octal digits
    * emergency: ADS-B emergency/priority status, a superset of the 7x00 squawks (2.2.3.2.7.8.1.1)
    * category: emitter category to identify particular aircraft or vehicle classes (values A0 - D7) (2.2.3.2.5.2)
    * nav_qnh: altimeter setting (QFE or QNH/QNE), hPa
    * nav_altitude_mcp: selected altitude from the Mode Control Panel / Flight Control Unit (MCP/FCU) or equivalent equipment
    * nav_altitude_fms: selected altitude from the Flight Management System (FMS) (2.2.3.2.7.1.3.3)
    * nav_heading: selected heading (True or Magnetic is not defined in DO-260B, mostly Magnetic as that is the de facto standard) (2.2.3.2.7.1.3.7)
    * nav_modes: set of engaged automation modes: 'autopilot', 'vnav', 'althold', 'approach', 'lnav', 'tcas'
    * lat, lon: the aircraft position in decimal degrees
    * nic: Navigation Integrity Category (2.2.3.2.7.2.6)
    * rc: Radius of Containment, meters; a measure of position integrity derived from NIC & supplementary bits. (2.2.3.2.7.2.6, Table 2-69)
    * seen_pos: how long ago (in seconds before "now") the position was last updated
    * version: ADS-B Version Number 0, 1, 2 (3-7 are reserved) (2.2.3.2.7.5)
    * nic_baro: Navigation Integrity Category for Barometric Altitude (2.2.5.1.35)
    * nac_p: Navigation Accuracy for Position (2.2.5.1.35)
    * nac_v: Navigation Accuracy for Velocity (2.2.5.1.19)
    * sil: Source Integity Level (2.2.5.1.40)
    * sil_type: interpretation of SIL: unknown, perhour, persample
    * gva: Geometric Vertical Accuracy (2.2.3.2.7.2.8)
    * sda: System Design Assurance (2.2.3.2.7.2.4.6)
    * modea: true if we seem to be also receiving Mode A responses from this aircraft
    * modec: true if we seem to be also receiving Mode C responses from this aircraft
    * mlat: list of fields derived from MLAT data
    * tisb: list of fields derived from TIS-B data
    * messages: total number of Mode S messages received from this aircraft
    * seen: how long ago (in seconds before "now") a message was last received from this aircraft
    * rssi: recent average RSSI (signal power), in dbFS; this will always be negative.

## **Backend processing:**


With the Julia programming language we perform the aforementioned data acquisition then permitting processing of data. Given that ADS-B messages arrive individually with specific information determined by their type codes, we utilize a hashmap data structure which is incrementally updated upon each message arrival. The hashmap has each aircraft identified by their unique ICAO code linking to a sub-hashmap which holds the most recent aircraft state. Upon receival of a new message it is checked against the current state hashmap and if it is updated the state hashmap is then merged to include the new data. In addition to the base ADS-B data, we also utilize rhumb line calculations to predict the trajectory of each aircraft. Rhumb lines allow for an estimation of trajectory more accurately than cartesian methods allow due to the natural spherical nature of the earth and therefore aircrafts. Specific methods of trajectory prediction with rhumb lines, also known as loxodromes, are numerous – however we utilized a basic form to find the predicted longitude and latitude based on the current longitude and latitude, ground speed and track angle. The equations used are then

<img src = "images/lat.png" alt = "lucid png"/>


Note however that these equations do not propagate uncertainty, and thus we utilize the ADS-B NACp and NACv uncertainty values, categorical values which characterize the 95% accuracy zone for position and velocity respectively. Essentially, these can be viewed as standard deviations of the respective values and thus we can propagate error in time and find

<img src = "images/eq2.png" alt = "lucid png"/>

These values are then communicated to the frontend along with the main body of the message through a custom websockets server which connects directly with a client on the frontend side. This allows for fast, live updating without the need for slower database operations or specific protocol use such as UDP (risks loss of packets), or TCP (slower method).


## **Frontend Visualization:**

The frontend is a web-based interface built with React and CesiumJs. 
**CesiumJS**, a powerful open-source library for 3D geospatial visualization. 
Cesium enables us to render aircraft as 3D objects flying over a photorealistic globe, complete with live updates of position, heading, altitude, and velocity. Users can interact with the globe in real time—zooming, panning, and selecting aircraft to view detailed tracking information. We embedded cesium with the react front end. React handles component state, user interaction, and UI updates, while Cesium manages the WebGL-based rendering of spatial data. 
Together, they create an immersive and intuitive interface for exploring aircraft behavior in 3D.
Hesperus tech stack brings together a high-performance computational backend (Julia), a lightweight and interactive frontend (React + CesiumJS), and real-time data streaming (WebSockets), all powered by a distributed network of Raspberry Pi receivers.


## **Project Results & Front End Visuals:**

Initial View: 
<img src = "images/mapone.png" alt = "lucid png"/>




Multiple Planes shown: 
<img src = "images/multplanes.png" alt = "multiple png"/>

Stats View: 
<img src = "images/stats_view.png" alt = "multiple png"/>

Airplane Trajectory: 
<img src = "images/airplane.png" alt = "multiple png"/>

Spherical Airplane Traj: 
<img src = "images/spherical.png" alt = "multiple png"/>


## **Challenges:**

We encountered some challenges working with CesiumJS, and integrating it into our system, as it required a deep understanding of the API and datastream. Developing Hesperus presented several technical challenges across both the frontend and backend. Integrating **CesiumJS** into a responsive React interface demanded a deep understanding of Cesium's rendering pipeline and efficient coordination of real-time updates, which was non-trivial given the asynchronous nature of WebSocket streams. On the backend, managing **real-time ADS-B data in Julia** required designing an architecture that could process, aggregate, and broadcast streaming aircraft data with minimal latency. We also had pymodeS but pivoted, once we realized a direct connection

 Julia’s relative lack of mature networking libraries compared to more mainstream languages also posed initial hurdles. Furthermore, determining the optimal architecture for connecting low-level **Raspberry Pi signal acquisition**, high-frequency JSON outputs from `dump1090-fa`, and the downstream visualization layer required iterative design and debugging. Ensuring the entire system was both performant and extensible proved to be a rewarding but complex endeavor.


## **Future work:**

In the future we would like to implement more sophisticated algorithms for trajectory prediction and collision detection.
 While collision detection now is limited to intersections of flight paths and possible future positions when taking into account uncertainties, a more advanced algorithm, notably a particle filter algorithm. This will allow for more sophisticated trajectory projection using time series data which continually improves upon itself by updating weights in a continuous sequence of Monte Carlo simulations. In addition to this, optimizations on both the frontend and backend are always welcome.

In the grand scheme of things, it is possible to also utilize multiple antennas and their TOA time deltas with hyperbolic triangulation to triangulate from where the message has been sent, which can provide message verification.


## **Git Repo Layout (File / Folder Layout of your project)**

GROUP_10_PROJECT/

├── backend/

│   ├── scripts/

│   │   └── run.jl

│   ├── src/

│   │   ├── backend.jl

│   │   ├── HTTPClient.jl

│   │   ├── package.jl

│   │   ├── processing.jl

│   │   └── test/

│   ├── .gitignore

│   ├── Manifest.toml

│   └── Project.toml

├── cesium_app/

│   ├── node_modules/

│   ├── src/

│   │   ├── app.js

│   │   └── style.css

│   ├── .gitignore

│   ├── index.html

│   ├── package-lock.json

│   └── package.json

├── images/

└── tasks/


## **Instructions for using the project:**

To run the backend the programs dump1090-fa and the Julia programming language must be installed. dump1090-fa must be installed inside of the backend directory of the repository. Instructions can be found in the dump1090-fa repository linked above. Then, from within the backend directory one must create the subdirectory data/ with the mkdir command. It is then possible to run the program with the command

./dump1090/dump1090 –write-json ./data/

In a separate terminal window, one can now run the Julia backend through the use of the command

julia –project=. scripts/[run.jl](run.jl)

This then begins the event loop for data extraction, waiting for a websocket client connection. In the last terminal window, one can now run the frontend which will initiate the client connection and the site. This can be performed with the command

npm run dev


## **Video Link:**

https://uofi.app.box.com/file/1867348338519 

## **Contributions:**

**Derek Warner (project lead):** Implemented the Julia backend processing code including the data fetching, validation, normalization and streaming to the frontend. Additionally implemented the uncertainty calculations and trajectory propagation using loxodrome/rhumb line equations. Additionally coordinated group activities and worked with team members to achieve the completed project.

**Vani Ramesh:** Setup the initial frontend, trying out different configurations and deciding on a Vite project. Worked on displaying planes with Cesium, creating an uncertainty visualization, and creating the terrain model.
 
**Swetha Yegappan:** I worked on modeling the uncertainty cone used to visualize aircraft position uncertainty in Cesium. I contributed to the Cesium frontend by integrating and refining these visualizations, including the real-time aircraft statistics and toggle switches. I also handled merging multiple branches and features in the product. 

**Sirihaasa Nallamothu:**

I worked on the julia backend, implemented the UDP sockets and helped out with determining the UDP structure. I worked on the cesium front end including airplane switching, and rendering airplane models. I also worked on drafting the final report. 

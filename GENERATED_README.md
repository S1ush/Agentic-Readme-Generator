# Weather Web Server

## Project Description

This is a weather web server built with Express.js that allows users to input a city name via a form on the homepage. The application fetches and displays the current temperature from the OpenWeatherMap API, handling errors for invalid inputs or API failures. The app includes basic static file serving for CSS.

## Key Features

- Weather data retrieval from OpenWeatherMap API
- User input via form submission
- Error handling for invalid inputs or API failures
- Static file serving for CSS

## File Structure

```
temp_repo/
├── public
│   └── css
│       └── style.css
├── views
│   └── index.ejs
├── .gitignore
├── giphy.gif
├── package-lock.json
├── package.json
├── README.md
└── server.js
```

## Installation

1. Clone the repository:
   ```bash
   git clone https://github.com/yourusername/temp_repo.git
   cd temp_repo
   ```

2. Install dependencies:
   ```bash
   npm install express ejs axios dotenv
   ```

3. Set up environment variables:
   Create a `.env` file in the root directory with your OpenWeatherMap API key:
   ```
   OPENWEATHER_API_KEY=your_api_key_here
   ```

## Configuration

1. Ensure you have an OpenWeatherMap API key. You can get one by signing up at [OpenWeatherMap](https://home.openweathermap.com/).

2. Create a `.env` file with your API key:
   ```
   OPENWEATHER_API_KEY=your_api_key_here
   ```

## Usage

1. Start the server:
   ```bash
   npm start
   ```

2. Open your browser to `http://localhost:3000` or `http://127.0.0.1:3000`

3. Enter a city name in the form and submit to see the weather.

## API Documentation

### OpenWeatherMap API

This application uses the OpenWeatherMap API to fetch weather data. The API endpoint used is:

```
https://api.openweathermap.org/data/2.5/weather?q={city name}&appid={API key}&units=metric
```

### Local API Endpoints

- **GET /** - Serve the homepage with the weather form
- **POST /** - Submit city name and display weather data
- **Error handling for invalid inputs or API failures**

## Testing

1. Test valid city input:
   - Enter a valid city name (e.g., "London")
   - Verify weather data is displayed

2. Test invalid city input:
   - Enter a non-existent city name
   - Verify appropriate error message is displayed

## Troubleshooting

If you encounter a "Cannot find module 'ejs'" error:

```bash
npm install ejs
```

## Contact

For issues or questions, please contact the project maintainers.

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.
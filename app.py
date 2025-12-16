import os
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
import mysql.connector
import google.generativeai as genai
import base64
from PIL import Image
import io
from datetime import datetime
from dotenv import load_dotenv

# Cargar variables de entorno
load_dotenv()

app = Flask(__name__)
CORS(app)

# Configuración desde .env
app.config['SECRET_KEY'] = os.getenv('FLASK_SECRET_KEY')
app.config['UPLOAD_FOLDER'] = os.getenv('UPLOAD_FOLDER', 'uploads')
app.config['MAX_CONTENT_LENGTH'] = int(os.getenv('MAX_CONTENT_LENGTH', 16777216))

# Configurar Gemini AI
genai.configure(api_key=os.getenv('GEMINI_API_KEY'))
model = genai.GenerativeModel('gemini-1.5-flash-latest')

def get_db_connection():
    return mysql.connector.connect(
        host=os.getenv('DB_HOST'),
        port=int(os.getenv('DB_PORT', 3306)),
        user=os.getenv('DB_USER'),
        password=os.getenv('DB_PASSWORD'),
        database=os.getenv('DB_NAME')
    )

@app.route('/')
def serve_frontend():
    return send_from_directory('.', 'index.html')

@app.route('/api/health', methods=['GET'])
def health_check():
    return jsonify({'status': 'healthy', 'timestamp': datetime.now().isoformat()})

@app.route('/api/describe-image', methods=['POST'])
def describe_image():
    try:
        # Verificar API key
        if not os.getenv('GEMINI_API_KEY'):
            return jsonify({'error': 'GEMINI_API_KEY no configurada'}), 500
        
        # Verificar imagen
        if 'image' not in request.files and 'image_base64' not in request.json:
            return jsonify({'error': 'No image provided'}), 400
        
        user_id = request.form.get('user_id', 1)
        detail_level = request.form.get('detail_level', 'medium')
        
        # Procesar imagen
        image = None
        if 'image' in request.files:
            image_file = request.files['image']
            if image_file.filename == '':
                return jsonify({'error': 'No image selected'}), 400
            image = Image.open(image_file)
        else:
            image_data = request.json.get('image_base64', '')
            if not image_data:
                return jsonify({'error': 'No base64 image data'}), 400
            
            try:
                if ',' in image_data:
                    image_data = image_data.split(',')[1]
                image_bytes = base64.b64decode(image_data)
                image = Image.open(io.BytesIO(image_bytes))
            except Exception as e:
                return jsonify({'error': f'Invalid base64 image: {str(e)}'}), 400
        
        # Convertir imagen para Gemini
        img_byte_arr = io.BytesIO()
        image.save(img_byte_arr, format='JPEG', quality=85)
        img_byte_arr = img_byte_arr.getvalue()
        
        # Prompt para Gemini
        prompt = f"""
        Describe esta imagen para una persona con discapacidad visual. 
        Nivel de detalle: {detail_level}
        
        Proporciona una descripción clara, útil y accesible en español.
        Incluye información sobre:
        - Escena general
        - Elementos principales y su ubicación
        - Colores y formas relevantes
        - Texto visible importante
        - Personas y sus actividades
        - Posibles obstáculos o elementos de interés
        
        Sé específico y descriptivo, pero mantén un lenguaje natural.
        """
        
        # Generar descripción
        response = model.generate_content([
            prompt,
            {"mime_type": "image/jpeg", "data": img_byte_arr}
        ])
        
        description = response.text
        
        # Guardar en base de datos
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO description_history (user_id, description) VALUES (%s, %s)",
            (user_id, description)
        )
        conn.commit()
        cursor.close()
        conn.close()
        
        return jsonify({
            'success': True,
            'description': description,
            'timestamp': datetime.now().isoformat()
        })
        
    except Exception as e:
        return jsonify({'error': f'Error interno: {str(e)}'}), 500

@app.route('/api/history/<int:user_id>', methods=['GET'])
def get_history(user_id):
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            "SELECT description, created_at FROM description_history WHERE user_id = %s ORDER BY created_at DESC LIMIT 10",
            (user_id,)
        )
        history = cursor.fetchall()
        
        for item in history:
            if item['created_at']:
                item['created_at'] = item['created_at'].isoformat()
        
        cursor.close()
        conn.close()
        
        return jsonify({'success': True, 'history': history})
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

if __name__ == '__main__':
    # Crear directorio de uploads si no existe
    if not os.path.exists(app.config['UPLOAD_FOLDER']):
        os.makedirs(app.config['UPLOAD_FOLDER'])
    
    host = os.getenv('HOST', '0.0.0.0')
    port = int(os.getenv('PORT', 5000))
    debug = os.getenv('FLASK_ENV') == 'development'
    
    print(f"🚀 Servidor iniciado en http://{host}:{port}")
    app.run(host=host, port=port, debug=debug)
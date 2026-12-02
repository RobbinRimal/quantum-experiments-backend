from django.contrib import admin
from django.urls import path
from django.http import HttpResponse  # 1. Import HttpResponse
from quantum_api_project.controller.view import run_quantum_circuit
from quantum_api_project.controller.view import create_circuit
from quantum_api_project.controller.view import optmize_circuit
from quantum_api_project.controller.view import optmize_circuit_image
from quantum_api_project.controller.view import optmize_compose_circuit


# 2. Add a simple homepage view function
def homepage(request):
    return HttpResponse("""
        <h1>Quantum API Server is Running</h1>
        <p>Use the endpoint: <code>/api/run-circuit/</code> to run your quantum tasks.</p>
    """)

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/run-circuit/', run_quantum_circuit, name='run-circuit'),
    path('api/draw-circuit/', create_circuit, name='draw_circuit'),
    path('api/optmize',optmize_circuit,name='optmize-circuit'),
    path('api/optmize/image',optmize_circuit_image,name='optmize-circuit_image'),
    path('api/compose',optmize_compose_circuit,name='optmize_compose_circuit'),
    path('', homepage, name='home'), 
]

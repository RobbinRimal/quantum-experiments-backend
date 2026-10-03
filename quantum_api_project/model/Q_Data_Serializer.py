from rest_framework import serializers

class Q_GateSerializer(serializers.Serializer):
        gate_name =serializers.CharField()
        qbits_index=serializers.ListField(
                child=serializers.IntegerField(),
                default=list,
        )

class QuantumCircuitSerilizer(serializers.Serializer):
            total_qbits=serializers.IntegerField(min_value=1)
            Q_GateSerializer(many=True)

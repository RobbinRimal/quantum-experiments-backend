from rest_framework import serializers


class Q_GateSerializer(serializers.Serializer):
         gate_name = serializers.CharField()
         qbits_index = serializers.ListField(
            child=serializers.IntegerField(min_value=0),
            allow_empty=False,
           )
         params = serializers.ListField(
                child=serializers.FloatField(),
                required=False,
                default=list,
         )


class QuantumCircuitSerializer(serializers.Serializer):
    total_qbits = serializers.IntegerField(min_value=1)
    gates = Q_GateSerializer(many=True)
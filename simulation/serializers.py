"""Serializadores DRF para la app simulation."""
from rest_framework import serializers


class CreateSimulationSerializer(serializers.Serializer):
    """Validación del body de POST /api/simulations/."""

    size = serializers.IntegerField(min_value=20, max_value=200)
    p = serializers.FloatField(min_value=0.0, max_value=1.0)
    f = serializers.FloatField(min_value=0.0, max_value=1.0)


class StepSerializer(serializers.Serializer):
    """Validación del body de POST /api/simulations/{id}/step/."""

    steps = serializers.IntegerField(min_value=1, max_value=1000, default=1)


class PatchSimulationSerializer(serializers.Serializer):
    """Validación del body de PATCH /api/simulations/{id}/.

    Ambos campos son opcionales pero al menos uno debe estar presente.
    """

    p = serializers.FloatField(min_value=0.0, max_value=1.0, required=False)
    f = serializers.FloatField(min_value=0.0, max_value=1.0, required=False)

    def validate(self, attrs):
        if "p" not in attrs and "f" not in attrs:
            raise serializers.ValidationError("Debes enviar al menos uno de los campos: p, f.")
        return attrs

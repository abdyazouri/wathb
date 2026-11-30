from rest_framework import serializers

from accounts.models import Role
from disputes.models import Dispute, DisputeEvent

# What workers and businesses see in place of an admin's phone number.
WATHB_TEAM = "إدارة وَثْب"


def visible_phone(context, person):
    """The phone of a person on a dispute, as the requesting user may see it.

    An admin's phone is shown only to admins; everyone else sees «إدارة وَثْب». Without a request
    in the context the viewer is unknown, so the admin's phone is hidden too.
    """
    if person is None:
        return None
    if person.role == Role.ADMIN or person.is_staff:
        request = context.get("request")
        viewer = getattr(request, "user", None)
        if not (viewer is not None and viewer.is_authenticated and viewer.role == Role.ADMIN):
            return WATHB_TEAM
    return person.phone


class DisputeEventSerializer(serializers.ModelSerializer):
    actor_phone = serializers.SerializerMethodField()

    class Meta:
        model = DisputeEvent
        fields = ["id", "actor_phone", "action", "notes", "timestamp"]
        read_only_fields = fields

    def get_actor_phone(self, obj):
        return visible_phone(self.context, obj.actor)


class DisputeSerializer(serializers.ModelSerializer):
    # An admin can raise a dispute too (phone-call resolution), so both use visible_phone.
    raised_by_phone = serializers.SerializerMethodField()
    assigned_to_phone = serializers.SerializerMethodField()
    wage_obligation_status = serializers.CharField(source="wage_obligation.status", read_only=True, default=None)
    disputed_declaration = serializers.SerializerMethodField()

    class Meta:
        model = Dispute
        fields = [
            "id", "category", "assignment", "wage_obligation", "wage_obligation_status",
            "disputed_declaration", "raised_by_phone", "description", "status",
            "assigned_to_phone", "created_at", "resolved_at", "resolution_notes",
        ]
        read_only_fields = [
            "id", "wage_obligation_status", "disputed_declaration", "raised_by_phone", "status",
            "assigned_to_phone", "created_at", "resolved_at", "resolution_notes",
        ]

    def get_raised_by_phone(self, obj):
        return visible_phone(self.context, obj.raised_by)

    def get_assigned_to_phone(self, obj):
        return visible_phone(self.context, obj.assigned_to)

    def get_disputed_declaration(self, obj):
        """The declaration an admin settles with verify/reject, if the wage is still disputed."""
        from wages.models import PaymentDeclarationStatus

        if obj.wage_obligation_id is None:
            return None
        pk = obj.wage_obligation.declarations.filter(
            status=PaymentDeclarationStatus.DISPUTED
        ).order_by("-declared_at").values_list("pk", flat=True).first()
        return str(pk) if pk else None


class DisputeCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Dispute
        fields = ["category", "assignment", "wage_obligation", "description"]

    def validate(self, attrs):
        user = self.context["request"].user
        assignment = attrs["assignment"]
        if assignment.worker != user and assignment.job.business.user != user:
            raise serializers.ValidationError("لست طرفاً في هذه المهمة.")
        return attrs

"""Ask a cloud account for one always-free server until there is room.

One run asks every ten minutes for about five and a half hours, then the workflow starts its own next run, so the
asking goes on day and night without depending on the scheduler. Everything about the account comes from repository
secrets; this script prints nothing that identifies it: no names, no ids, no addresses, no error text from the provider.
"""
import os
import sys
import time

import oci

SHAPE = 'VM.Standard.A1.Flex'
SIZES = ((2, 12), (1, 6))            # processors, GB: one size per run, in turn
FULL = ('out of host capacity', 'out of capacity')


def main():
    env = os.environ
    config = dict(user=env['OCI_USER'], tenancy=env['OCI_TENANCY'], fingerprint=env['OCI_FINGERPRINT'],
                  region=env['OCI_REGION'], key_content=env['OCI_KEY'])
    name, network = env['INSTANCE_NAME'], env['NETWORK_NAME']
    compartment = config['tenancy']
    compute = oci.core.ComputeClient(config)
    net = oci.core.VirtualNetworkClient(config)
    identity = oci.identity.IdentityClient(config)

    for instance in compute.list_instances(compartment, display_name=name).data:
        if instance.lifecycle_state not in ('TERMINATED', 'TERMINATING'):
            print('the server exists; nothing to ask')
            return 'exists'
    vcns = [v for v in net.list_vcns(compartment, display_name=network).data if v.lifecycle_state == 'AVAILABLE']
    subnets = [s for s in net.list_subnets(compartment, vcn_id=vcns[0].id).data if s.lifecycle_state == 'AVAILABLE'] if vcns else []
    if not subnets:
        print('the network is not there; nothing asked')
        return
    images = [i for i in compute.list_images(compartment, operating_system='Canonical Ubuntu', operating_system_version='24.04',
                                             shape=SHAPE, sort_by='TIMECREATED', sort_order='DESC').data
              if 'minimal' not in i.display_name.lower()]
    if not images:
        print('no image found; nothing asked')
        return
    ocpus, memory = SIZES[int(time.time() // 600) % len(SIZES)]
    answers = []
    for number, zone in enumerate(identity.list_availability_domains(compartment).data, 1):
        details = oci.core.models.LaunchInstanceDetails(
            compartment_id=compartment, availability_domain=zone.name, display_name=name, shape=SHAPE,
            shape_config=oci.core.models.LaunchInstanceShapeConfigDetails(ocpus=ocpus, memory_in_gbs=memory),
            source_details=oci.core.models.InstanceSourceViaImageDetails(image_id=images[0].id),
            create_vnic_details=oci.core.models.CreateVnicDetails(subnet_id=subnets[0].id, assign_public_ip=True),
            metadata=dict(ssh_authorized_keys=env['SSH_PUBLIC_KEY']))
        try:
            compute.launch_instance(details)
        except oci.exceptions.ServiceError as problem:
            if any(word in str(problem.message or '').lower() for word in FULL):
                answers.append('zone %d full' % number)
                continue
            if problem.status == 429:
                answers.append('asked too often')
                break
            print('stopped on an unexpected answer (%s)' % problem.status)
            return
        print('CREATED (%d processors, %d GB)' % (ocpus, memory))
        return True
    print('no room yet (%d/%d: %s)' % (ocpus, memory, ', '.join(answers)))


def once():
    try:
        return main()
    except Exception as problem:      # never print the provider's text: it can name the account
        print('could not ask this time (%s)' % type(problem).__name__)


def note(again):
    path = os.environ.get('GITHUB_OUTPUT')
    if path:
        with open(path, 'a') as handle:
            handle.write('again=%s\n' % ('true' if again else 'false'))


if __name__ == '__main__':
    end = time.time() + 60 * int(os.environ.get('LOOP_MINUTES', '0') or 0)
    while True:
        result = once()
        sys.stdout.flush()
        if result is True:
            # The one run that creates the server ends as "failed" on purpose: a failed run is what GitHub sends an
            # email about, so the owner hears the good news. Every other run ends as a success.
            note(False)
            sys.exit(1)
        if result == 'exists':
            note(False)
            sys.exit(0)
        # Next ask at minute 3, 13, 23, ...: five minutes away from the owner's own computer, which asks at 8, 18, ...
        wait = (180 - time.time() % 600) % 600 or 600
        if time.time() + wait > end:
            note(True)
            sys.exit(0)
        time.sleep(wait)
